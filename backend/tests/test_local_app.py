"""The downloaded app: settings, the in-app run queue, card data, migrations and the local web server."""

import json
import threading
from pathlib import Path
from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from conftest import DECK_TEXT, Env, GamePool, make_settings
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import config, prefs
from app.api.main import create_local_app
from app.cards.setup import CardSync
from app.migrate import upgrade
from app.models import Base, Game, Run
from app.models.base import make_engine
from app.workers import jobs
from app.workers.local import LocalRunner


def test_suggested_engines_fit_cores_and_memory() -> None:
    assert config.suggested_engines(cpus=8, memory_gb=16) == 7  # (16 - 2) / 2
    assert config.suggested_engines(cpus=4, memory_gb=64) == 4
    assert config.suggested_engines(cpus=8, memory_gb=3) == 1  # always at least one
    assert config.suggested_engines(cpus=2, memory_gb=None) == 2


def test_suggested_engines_count_cores_not_threads(monkeypatch: pytest.MonkeyPatch) -> None:
    config.physical_cores.cache_clear()
    monkeypatch.setattr(config, "cpu_count", lambda: 16)
    monkeypatch.setattr(config, "_linux_cores", lambda: 8)
    monkeypatch.setattr(config, "_windows_cores", lambda: 8)
    try:
        assert config.physical_cores() == 8
        assert config.suggested_engines(memory_gb=64) == 8
        monkeypatch.setattr(config, "_linux_cores", lambda: None)
        monkeypatch.setattr(config, "_windows_cores", lambda: None)
        config.physical_cores.cache_clear()
        assert config.physical_cores() == 16  # unreadable: falls back to threads
    finally:
        config.physical_cores.cache_clear()


def test_physical_cores_reads_this_machine() -> None:
    config.physical_cores.cache_clear()
    assert 1 <= config.physical_cores() <= config.cpu_count()


def test_data_folder_follows_the_platform(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert config.default_home() == tmp_path / "mtg-sim"
    monkeypatch.setattr(config.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert config.default_home() == tmp_path / "Local" / "mtg-sim"
    monkeypatch.setenv("MTGSIM_HOME", str(tmp_path / "x"))
    s = config.Settings.from_env()
    assert (
        s.home == tmp_path / "x"
        and s.database_url.startswith("sqlite:///")
        and s.storage_dir.parent == s.home
    )


def test_engine_count_prefers_env_then_settings_page(tmp_path: Path) -> None:
    cfg = make_settings(tmp_path, engines=None)
    assert prefs.engine_count(cfg) == config.suggested_engines()
    prefs.save(cfg.home, {"engines": 3})
    assert prefs.engine_count(cfg) == 3 and prefs.load(cfg.home) == {"engines": 3}
    assert prefs.engine_count(make_settings(tmp_path, engines=5)) == 5


def test_local_runner_plays_leftover_then_new_runs_in_order(env: Env) -> None:
    # The test database is one in-memory connection, so the API is only called while the runner is idle.
    c = env.sign_in()
    ids = [c.post("/decks", json={"text": DECK_TEXT.format(i=i)}).json()["id"] for i in range(4)]
    first = c.post("/runs", json={"deck_ids": ids, "game_count": 10}).json()["id"]
    second = c.post("/runs", json={"deck_ids": ids, "game_count": 10}).json()["id"]
    with env.sessions() as s:  # left playing when the app closed
        r = s.get(Run, first)
        assert r is not None
        r.status = "running"
        s.commit()
    played: list[int] = []
    finished = threading.Semaphore(0)

    def execute(rid: int, sessions: Any, cfg: Any) -> str:
        played.append(rid)
        status = jobs.execute_run(rid, sessions, GamePool(), cfg)
        finished.release()
        return status

    runner = LocalRunner(env.sessions, env.cfg, execute)
    assert runner.start() == [first, second]
    assert finished.acquire(timeout=10) and finished.acquire(timeout=10)
    third = c.post("/runs", json={"deck_ids": ids, "game_count": 10}).json()["id"]
    runner.enqueue(third)
    assert finished.acquire(timeout=10)
    runner.stop()
    assert played == [first, second, third]
    statuses = [c.get(f"/runs/{i}").json()["status"] for i in (first, second, third)]
    assert statuses == ["finished", "finished", "finished"]


def test_closing_the_app_leaves_the_run_to_resume(env: Env) -> None:
    """Games cut short by closing the app aren't saved as failed; the run resumes next time."""
    c = env.sign_in()
    ids = [c.post("/decks", json={"text": DECK_TEXT.format(i=i)}).json()["id"] for i in range(4)]
    rid = c.post("/runs", json={"deck_ids": ids, "game_count": 10}).json()["id"]

    def on_game(n: int) -> None:
        if n == 3:
            jobs.SHUTTING_DOWN.set()

    try:
        assert jobs.execute_run(rid, env.sessions, GamePool(on_game=on_game), env.cfg) == "interrupted"
    finally:
        jobs.SHUTTING_DOWN.clear()
    with env.sessions() as s:
        assert s.scalar(select(Run.status).where(Run.id == rid)) == "running"
        saved = s.scalar(select(func.count()).select_from(Game).where(Game.run_id == rid))
        assert saved is not None and saved < 10
        assert not s.scalar(select(func.count()).select_from(Game).where(Game.error.is_not(None)))


def test_migrations_match_the_models_on_sqlite(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    upgrade(url)
    upgrade(url)  # a second start changes nothing
    with make_engine(url).connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def scryfall_file(path: Path, kind: str = "oracle_cards") -> Path:
    cards = [
        {
            "oracle_id": "o1",
            "id": "s1",
            "name": "Forest",
            "type_line": "Basic Land — Forest",
            "color_identity": ["G"],
            "legalities": {"commander": "legal"},
            "layout": "normal",
        }
    ]
    if kind == "unique_artwork":
        cards[0]["flavor_name"] = "Woodland Home"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cards), encoding="utf-8")
    return path


def test_card_sync_downloads_and_loads_cards(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{(tmp_path / 'c.db').as_posix()}")
    Base.metadata.create_all(engine)
    reloaded: list[bool] = []
    sync = CardSync(engine, tmp_path / "scryfall", lambda: reloaded.append(True), scryfall_file)
    assert sync.start()
    sync.wait(10)
    got = sync.status()
    assert got["cards"] == 1 and got["aliases"] == 1 and got["error"] is None and not got["syncing"]
    assert reloaded and not list((tmp_path / "scryfall").glob("*.json"))  # the big files are removed


def test_card_sync_reports_a_failed_download(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{(tmp_path / 'c.db').as_posix()}")
    Base.metadata.create_all(engine)

    def offline(dest: Path, kind: str = "oracle_cards") -> Path:
        raise OSError("no internet")

    sync = CardSync(engine, tmp_path / "scryfall", None, offline)
    sync.start()
    sync.wait(10)
    assert "no internet" in sync.status()["error"] and sync.status()["cards"] == 0


@pytest.fixture
def local(tmp_path: Path) -> TestClient:
    web = tmp_path / "web"
    (web / "runs").mkdir(parents=True)
    (web / "index.html").write_text("<html>mtg-sim home</html>")
    (web / "runs" / "index.html").write_text("<html>runs</html>")
    cfg = make_settings(
        tmp_path, database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}", web_dir=web, engines=None
    )
    upgrade(cfg.database_url)
    app = create_local_app(cfg, start_background=False)
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_local_app_serves_pages_and_api(local: TestClient) -> None:
    assert "home" in local.get("/").text
    assert "runs" in local.get("/runs/").text
    assert local.get("/api/health").json() == {"status": "ok", "app": "mtg-sim"}
    assert local.get("/").headers["x-frame-options"] == "DENY"
    d = local.post(
        "/api/decks", json={"text": DECK_TEXT.format(i=1)}, headers={"origin": "http://127.0.0.1:8765"}
    )
    assert d.status_code == 201
    st = local.get("/api/app/status").json()
    assert st["cards"]["cards"] == 0 and st["engines"] >= 1 and st["engines_fixed"] is False
    assert local.put("/api/app/settings", json={"engines": 2}).json()["engines"] == 2
    assert local.put("/api/app/settings", json={"engines": 0}).status_code == 422


def test_pages_are_revalidated_and_hashed_scripts_cached(tmp_path: Path, local: TestClient) -> None:
    # KI-40: after an update, a cached old page asked for script files the new version had removed
    web = tmp_path / "web"
    (web / "_next" / "static" / "chunks").mkdir(parents=True)
    (web / "_next" / "static" / "chunks" / "app-1a2b.js").write_text("js")
    (web / "runs" / "index.txt").write_text("rsc")
    assert local.get("/").headers["cache-control"] == "no-cache"
    assert local.get("/runs/").headers["cache-control"] == "no-cache"
    assert local.get("/runs/index.txt").headers["cache-control"] == "no-cache"
    assert "immutable" in local.get("/_next/static/chunks/app-1a2b.js").headers["cache-control"]
    assert "cache-control" not in local.get("/api/health").headers


def test_local_app_refuses_other_sites(local: TestClient) -> None:
    # DNS rebinding: a page on evil.test whose name points at 127.0.0.1
    assert local.get("/api/decks", headers={"host": "evil.test:8765"}).status_code == 403
    # a form or fetch on another site posting to the app
    r = local.post(
        "/api/decks", json={"text": DECK_TEXT.format(i=1)}, headers={"origin": "https://evil.test"}
    )
    assert r.status_code == 403
    assert local.get("/api/decks", headers={"host": "localhost:8765"}).status_code == 200


def test_bundle_finds_its_pieces(tmp_path: Path) -> None:
    from app.bundle import bundle_env, bundle_root

    (tmp_path / "engine").mkdir()
    (tmp_path / "engine" / "engine-bridge.jar").write_text("jar")
    py = tmp_path / "python" / "bin" / "python3"
    py.parent.mkdir(parents=True)
    py.write_text("")
    assert bundle_root(py) == tmp_path
    assert bundle_root(tmp_path.parent / "elsewhere") is None
    env = bundle_env(tmp_path)
    assert env["MTGSIM_FORGE_ASSETS"] == str(tmp_path / "forge") and env["MTGSIM_WEB_DIR"] == str(
        tmp_path / "web"
    )
