"""Runs on Windows: games never pile up past the engine count, and nothing on the side fails a run
(a stray line on Java's stdout, a live log that can't be deleted for a moment, a stale live log)."""

import stat
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from test_batch import FakePool, decks

from app.engine.bridge import FIXED_JAVA_OPTS, Bridge, BridgeConfig, BridgeError, BridgePool
from app.runs import batch
from app.runs.batch import LiveSink, ended_path, live_path, remove_file, run_batch
from app.runs.rules import preset

SLOW = """#!/bin/sh
echo 'OpenJDK 64-Bit Server VM warning: INFO: os::commit_memory failed'
echo '{"type":"ready","engine_version":"fake"}'
while read line; do
  case "$line" in
    *quit*) exit 0 ;;
    *) sleep 0.2; echo 'stray output'; echo '{"type":"result","game":"x"}' ;;
  esac
done
"""


def fake_java(tmp_path: Path, body: str = SLOW) -> BridgeConfig:
    script = tmp_path / "java"
    script.write_text(body)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return BridgeConfig(jar=tmp_path / "x.jar", forge_assets=tmp_path, java=str(script), java_opts=())


def test_bridge_skips_lines_that_are_not_json(tmp_path: Path) -> None:
    with Bridge(fake_java(tmp_path)) as b:
        assert b.engine_version == "fake"
        assert b.run_game({"game_id": "1"})["game"] == "x"


def test_java_warnings_go_to_stderr_and_files_are_utf8() -> None:
    assert "-XX:+DisplayVMOutputToStderr" in FIXED_JAVA_OPTS
    assert "-Dfile.encoding=UTF-8" in FIXED_JAVA_OPTS


def test_games_count_as_playing_only_while_on_an_engine(tmp_path: Path) -> None:
    """A game's live log (what the page counts as "being played") opens once it has an engine and is
    marked ended as soon as the game is over, so the count never goes past the number of engines."""
    pool = BridgePool(fake_java(tmp_path), 2)
    lock = threading.Lock()
    playing = 0
    most = 0

    class Sink:
        def __call__(self, ev: Any) -> None:
            pass

        def finished(self) -> None:
            nonlocal playing
            with lock:
                playing -= 1

    def sink_for(req: dict[str, Any]) -> Sink:
        nonlocal playing, most
        with lock:
            playing += 1
            most = max(most, playing)
        return Sink()

    try:
        for _ in pool.map_games([{"game_id": str(i)} for i in range(8)], sink_for):
            time.sleep(0.3)  # a slow caller: finished games wait to be saved
    finally:
        pool.close()
    assert most == 2 and playing == 0


def test_live_sink_marks_the_game_ended(tmp_path: Path) -> None:
    (tmp_path / "games").mkdir()
    buf: list[dict[str, Any]] = []
    sink = LiveSink(live_path(tmp_path, 4), [1, 0], buf)
    sink({"type": "turn_start"})
    assert live_path(tmp_path, 4).exists()
    sink.finished()
    sink({"type": "late"})  # ignored by the file, kept in the buffer
    assert not live_path(tmp_path, 4).exists()
    assert ended_path(live_path(tmp_path, 4)).read_text().count("\n") == 2
    assert len(buf) == 2


def test_an_unexpected_error_fails_the_game_not_the_run(tmp_path: Path) -> None:
    pool = BridgePool(fake_java(tmp_path), 1)

    def sink_for(req: dict[str, Any]) -> Any:
        if req["game_id"] == "1":
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad byte")
        return None

    try:
        got = {
            req["game_id"]: res for req, res in pool.map_games([{"game_id": "0"}, {"game_id": "1"}], sink_for)
        }
    finally:
        pool.close()
    assert got["0"]["game"] == "x"
    assert "UnicodeDecodeError" in str(got["1"])


def test_remove_file_retries_then_gives_up_quietly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "0001.live.jsonl"
    f.write_text("x")
    calls = 0
    real = Path.unlink

    def locked_twice(self: Path, missing_ok: bool = False) -> None:
        nonlocal calls
        calls += 1
        if calls <= 2:
            raise PermissionError(32, "The process cannot access the file because it is being used")
        real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", locked_twice)
    monkeypatch.setattr(batch.time, "sleep", lambda s: None)
    remove_file(f)
    assert calls == 3 and not f.exists()

    def always_locked(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError(32, "in use")

    monkeypatch.setattr(Path, "unlink", always_locked)
    remove_file(f)  # no exception


def test_run_removes_stale_live_logs(tmp_path: Path) -> None:
    games = tmp_path / "games"
    games.mkdir()
    for i in (3, 5, 7):
        live_path(tmp_path, i).write_text("{}\n")
    run_batch(FakePool(), decks(4), preset("standard", "4p"), 2, 42, tmp_path)  # type: ignore[arg-type]
    assert list(games.glob("*.live.jsonl")) == []


def test_a_live_log_that_cant_be_deleted_doesnt_fail_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = Path.unlink

    def no_live_deletes(self: Path, missing_ok: bool = False) -> None:
        if self.name.endswith(".live.jsonl"):
            raise PermissionError(32, "in use")
        real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", no_live_deletes)
    monkeypatch.setattr(batch.time, "sleep", lambda s: None)
    res = run_batch(FakePool(), decks(4), preset("standard", "4p"), 4, 42, tmp_path)  # type: ignore[arg-type]
    assert len(res.finished) == 4


def test_a_dead_engine_fails_one_game_and_restarts(tmp_path: Path) -> None:
    """A JVM that dies between games (a broken pipe on Windows) fails that game; the next one restarts it."""
    with Bridge(fake_java(tmp_path)) as b:
        assert b._proc is not None
        b._proc.kill()
        b._proc.wait()
        b.alive = lambda: True  # type: ignore[method-assign]  # died just after the check
        with pytest.raises(BridgeError, match="bridge exited"):
            b.run_game({"game_id": "1"})
        del b.alive
        assert b.run_game({"game_id": "2"})["game"] == "x"
