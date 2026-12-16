"""The app updating itself from GitHub Releases: finding the right file, checking it, installing it."""

import hashlib
import stat
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import make_settings
from fastapi.testclient import TestClient

from app import updates
from app.api.main import create_local_app
from app.migrate import upgrade
from app.updates import Install, Updater, detect_install, parse_release

PAYLOAD = b"new version " * 1000
SHA = hashlib.sha256(PAYLOAD).hexdigest()


def release_json(tag: str = "v0.2", digest: str | None = f"sha256:{SHA}") -> dict[str, Any]:
    asset = {
        "browser_download_url": "https://github.com/x/y/releases/download/v0.2/",
        "size": len(PAYLOAD),
        "digest": digest,
    }
    return {
        "tag_name": tag,
        "html_url": f"https://github.com/x/y/releases/tag/{tag}",
        "draft": False,
        "prerelease": False,
        "assets": [
            {**asset, "name": "MTG-Sim-0.2-x86_64.AppImage"},
            {**asset, "name": "MTG-Sim-Setup-0.2.exe"},
        ],
    }


def fake_download(payload: bytes = PAYLOAD) -> Callable[[str, Path, Callable[[int, int | None], None]], None]:
    def download(url: str, dest: Path, progress: Callable[[int, int | None], None]) -> None:
        dest.write_bytes(payload)
        progress(len(payload), len(payload))

    return download


def appimage(tmp_path: Path) -> Install:
    target = tmp_path / "apps" / "MTG-Sim-0.1-x86_64.AppImage"
    target.parent.mkdir()
    target.write_bytes(b"old version")
    target.chmod(0o755)
    found = detect_install(environ={"APPIMAGE": str(target)}, platform="linux")
    assert found is not None
    return found


def make(tmp_path: Path, install: Install | None, auto: bool = True, **kw: Any) -> Updater:
    kw.setdefault("fetch", lambda repo: release_json())
    kw.setdefault("download", fake_download())
    return Updater(tmp_path / "home", "0.1", "x/y", auto=lambda: auto, install=install, **kw)


def wait_for(u: Updater, state: str) -> None:
    deadline = time.monotonic() + 5
    while u.state != state and time.monotonic() < deadline:
        time.sleep(0.01)
    assert u.state == state, (u.state, u.error)


def test_versions_compare_as_numbers() -> None:
    assert updates.newer("v0.10", "0.9") and updates.newer("V0.2", "0.1.5") and updates.newer("1.0.1", "1.0")
    assert not updates.newer("v0.1", "0.1.0") and not updates.newer("v0.1", "0.2")
    assert updates.updates_allowed("0.2", {})
    assert not updates.updates_allowed("0.0.0-dev", {}) and not updates.updates_allowed(
        "0.0.0-ci.abc1234", {}
    )
    assert not updates.updates_allowed("0.2", {"MTGSIM_UPDATES": "0"})


def test_finds_how_the_app_was_installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "MTG Sim"
    (root / "engine").mkdir(parents=True)
    (root / "engine" / "engine-bridge.jar").write_text("jar")
    exe = root / "python" / "pythonw.exe"
    exe.parent.mkdir()
    exe.write_text("")
    assert detect_install(str(exe), {}, "win32") is None  # the zip: no uninstaller, so no installer to run
    (root / "unins000.exe").write_text("")
    win = detect_install(str(exe), {}, "win32")
    assert win is not None and win.kind == "windows" and win.target == root
    assert detect_install(str(exe), {}, "linux") is None  # not an AppImage
    linux = appimage(tmp_path)
    assert linux.kind == "appimage"
    with monkeypatch.context() as m:  # in a folder like /opt it can't be replaced, so only the link shows
        m.setattr(updates.os, "access", lambda path, mode: False)
        assert detect_install(environ={"APPIMAGE": str(linux.target)}, platform="linux") is None
    # each picks its own file from the release
    w, a = parse_release(release_json(), win), parse_release(release_json(), linux)
    assert w is not None and w.asset_name == "MTG-Sim-Setup-0.2.exe" and w.sha256 == SHA
    assert a is not None and a.asset_name == "MTG-Sim-0.2-x86_64.AppImage" and a.version == "0.2"
    other = parse_release(release_json(), None)
    assert other is not None and other.asset_url is None
    assert parse_release({**release_json(), "prerelease": True}, linux) is None


def test_downloads_checks_and_replaces_the_appimage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install = appimage(tmp_path)
    started: list[list[str]] = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: started.append(args))
    u = make(tmp_path, install)
    (u.folder).mkdir(parents=True)
    (u.folder / "MTG-Sim-0.1.5-x86_64.AppImage").write_text("an older download")
    u.check()
    wait_for(u, "ready")
    st = u.status()
    assert st["available"] and st["version"] == "0.2" and st["can_install"] and st["progress"] == 1.0
    assert [f.name for f in u.folder.iterdir()] == ["MTG-Sim-0.2-x86_64.AppImage"]  # old one tidied away
    # closing the app installs it: same file name, still executable, nothing started
    assert u.apply({}, environ={})
    assert install.target.read_bytes() == PAYLOAD and install.target.stat().st_mode & stat.S_IXUSR
    assert started == [] and not list(u.folder.iterdir())


def test_restart_starts_the_new_version_with_its_own_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install = appimage(tmp_path)
    started: list[tuple[list[str], dict[str, str]]] = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: started.append((args, kw["env"])))
    u = make(tmp_path, install, auto=False)
    u.check()
    assert u.state == "idle" and u.status()["available"]  # automatic updates off: nothing downloaded
    assert not u.install_on_exit()
    assert u.download()
    wait_for(u, "ready")
    assert not u.install_on_exit()  # off, so closing the app leaves it alone...
    u.restart = True  # ...but "Restart now" installs it
    old_env = {"MTGSIM_JAVA": "/tmp/.mount_old/java/bin/java", "APPIMAGE": "x", "HOME": "/home/me"}
    assert u.apply({"MTGSIM_JAVA": "/tmp/.mount_old/java/bin/java"}, environ=old_env)
    assert started == [([str(install.target)], {"HOME": "/home/me"})]


def test_windows_runs_the_installer_quietly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install = Install("windows", updates.re.compile(r"^MTG-Sim-Setup-.+\.exe$"), tmp_path / "MTG Sim")
    calls: list[tuple[list[str], int]] = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: calls.append((args, kw["creationflags"])))
    u = make(tmp_path, install)
    u.check()
    wait_for(u, "ready")
    u.restart = True
    assert u.apply({}, environ={})
    args, flags = calls[0]
    assert args[0] == str(u.folder / "MTG-Sim-Setup-0.2.exe")
    assert "/SILENT" in args and "/CLOSEAPPLICATIONS" in args and args[-1] == "/relaunch=1"
    assert flags & updates.CREATE_BREAKAWAY_FROM_JOB  # outlives the app's job object


def test_a_damaged_download_is_refused(tmp_path: Path) -> None:
    install = appimage(tmp_path)
    u = make(tmp_path, install, download=fake_download(b"x" * len(PAYLOAD)))
    u.check()
    wait_for(u, "error")
    assert "doesn't match" in (u.error or "") and not u.install_on_exit()
    assert not u.apply({}, environ={}) and install.target.read_bytes() == b"old version"
    assert not list(u.folder.iterdir())  # the bad file is gone


def test_no_update_when_current_offline_or_not_installed(tmp_path: Path) -> None:
    install = appimage(tmp_path)
    same = make(tmp_path, install, fetch=lambda repo: release_json("v0.1"))
    same.check()
    assert same.state == "idle" and not same.status()["available"]

    def offline(repo: str) -> dict[str, Any]:
        raise OSError("no network")

    off = make(tmp_path, install, fetch=offline)
    off.check()
    assert off.state == "idle" and off.error is None
    # a copy that can't install itself only shows the release page
    plain = make(tmp_path, None)
    plain.check()
    st = plain.status()
    assert st["available"] and not st["can_install"] and st["url"].endswith("/v0.2") and plain.state == "idle"
    dev = make(tmp_path, install, allowed=False)
    dev.check()
    assert dev.latest is None


def test_settings_page_turns_automatic_updates_off(tmp_path: Path) -> None:
    cfg = make_settings(
        tmp_path,
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        engines=None,
        home=tmp_path / "h",
    )
    upgrade(cfg.database_url)
    app = create_local_app(cfg, start_background=False)
    c = TestClient(app, base_url="http://127.0.0.1:8765")
    st = c.get("/api/app/status").json()
    assert st["auto_update"] is True and st["update"]["available"] is False
    st = c.put("/api/app/settings", json={"auto_update": False}).json()
    assert st["auto_update"] is False and st["engines"] >= 1
    assert c.put("/api/app/settings", json={"engines": 2}).json()["auto_update"] is False  # kept
    assert c.post("/api/app/update/restart").status_code == 409  # nothing downloaded
    assert c.post("/api/app/update/download").status_code == 409  # no new version known


def test_restart_now_closes_the_app_to_install(tmp_path: Path) -> None:
    cfg = make_settings(tmp_path, database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}", engines=None)
    upgrade(cfg.database_url)
    app = create_local_app(cfg, start_background=False)
    u = make(tmp_path, appimage(tmp_path))
    u.check()
    wait_for(u, "ready")
    closed: list[bool] = []
    app.state.api.state.updater = u
    app.state.api.state.quit = lambda: closed.append(True)
    c = TestClient(app, base_url="http://127.0.0.1:8765")
    assert c.get("/api/app/status").json()["update"]["state"] == "ready"
    assert c.post("/api/app/update/restart").json() == {"status": "restarting"}
    time.sleep(0.8)
    assert closed == [True] and u.restart and u.install_on_exit()
