"""An engine that goes bad during a long run is replaced, and the game it crashed is played again (KI-F50)."""

import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.engine import bridge as bridge_mod
from app.engine.bridge import BadRequest, BridgeConfig, BridgeError, BridgePool

# Each start of this "java" adds a line to ``starts``. $n is how many games this engine has been sent.
FAKE = """#!/bin/sh
echo start >> {starts}
echo '{{"type":"ready","engine_version":"fake"}}'
n=0
while read line; do
  case "$line" in *quit*) exit 0 ;; esac
  n=$((n+1))
  {body}
done
"""
WIN = """echo '{"type":"result","end_reason":"win"}'"""
OOM = (
    """echo '{"type":"result","end_reason":"error","error":"java.lang.OutOfMemoryError: Java heap space"}'"""
)
EVENT = """echo '{"type":"event","event":{"n":1}}'"""

Play = Callable[..., tuple[list[dict[str, Any] | BridgeError], int]]


@pytest.fixture
def play(tmp_path: Path) -> Play:
    def run(body: str, games: int, on_event: Any = None) -> tuple[list[Any], int]:
        script, starts = tmp_path / "java", tmp_path / "starts"
        script.write_text(FAKE.format(starts=starts, body=body))
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        cfg = BridgeConfig(jar=tmp_path / "x.jar", forge_assets=tmp_path, java=str(script), java_opts=())
        with BridgePool(cfg, 1) as pool:
            requests = [{"game_id": f"{i:04d}"} for i in range(games)]
            got = [res for _, res in pool.map_games(requests, on_event)]
        return got, len(starts.read_text().splitlines())

    return run


def reasons(results: list[Any]) -> list[Any]:
    return [type(r).__name__ if isinstance(r, BridgeError) else r["end_reason"] for r in results]


def test_an_engine_out_of_memory_does_not_spoil_the_rest_of_the_run(play: Play) -> None:
    # every game after an engine's third crashes, which is what John's 10,000-game run did
    got, starts = play(f"if [ $n -gt 3 ]; then {OOM}; else {WIN}; fi", 12)
    assert reasons(got) == ["win"] * 12
    assert starts == 4


@pytest.mark.parametrize("crash", ["exit 1", """echo '{"type":"error","message":"OutOfMemoryError"}'"""])
def test_an_engine_that_dies_or_answers_with_an_error_is_replaced(play: Play, crash: str) -> None:
    got, _ = play(f"if [ $n -gt 2 ]; then {crash}; else {WIN}; fi", 6)
    assert reasons(got) == ["win"] * 6


def test_the_replay_gets_a_new_event_sink(play: Play) -> None:
    sinks: dict[str, list[Any]] = {}

    def sink_for(req: dict[str, Any]) -> Any:
        buf = sinks[req["game_id"]] = []
        return buf.append

    play(f"{EVENT}; if [ $n -gt 1 ]; then {OOM}; else {WIN}; fi", 2, sink_for)
    assert sinks == {"0000": [{"n": 1}], "0001": [{"n": 1}]}  # the crashed game's events are dropped


def test_a_game_that_also_crashes_a_fresh_engine_is_kept_as_a_crash(play: Play) -> None:
    got, starts = play(f'case "$line" in *0001*) {OOM} ;; *) {WIN} ;; esac', 3)
    assert reasons(got) == ["win", "error", "win"]
    assert starts == 2


def test_a_bad_request_is_not_played_again(play: Play) -> None:
    got, starts = play("""echo '{"type":"error","message":"unknown card","bad_request":true}'""", 3)
    assert all(isinstance(r, BadRequest) for r in got)
    assert starts == 1


def test_an_engine_is_replaced_when_it_asks_to_be(play: Play) -> None:
    got, starts = play("""echo '{"type":"result","end_reason":"win","restart":"memory is 80% full"}'""", 3)
    assert got == [{"type": "result", "end_reason": "win"}] * 3
    assert starts == 3


def test_an_engine_is_replaced_after_enough_games(play: Play, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bridge_mod, "RESTART_AFTER_GAMES", 4)
    got, starts = play(WIN, 9)
    assert reasons(got) == ["win"] * 9
    assert starts == 3
