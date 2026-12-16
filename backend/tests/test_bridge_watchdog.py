"""A JVM that hangs mid-game is killed at the deadline, the game fails, and the next game gets a new JVM."""

import stat
import time
from pathlib import Path

import pytest

from app.engine import bridge as bridge_mod
from app.engine.bridge import DEFAULT_JAVA_OPTS, Bridge, BridgeConfig, BridgeError, game_deadline

READY = 'echo \'{"type":"ready","engine_version":"fake"}\''
RESULT = 'echo \'{"type":"result","end_reason":"win"}\''


def fake_java(tmp_path: Path, body: str) -> BridgeConfig:
    script = tmp_path / "java"
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return BridgeConfig(jar=tmp_path / "x.jar", forge_assets=tmp_path, java=str(script), java_opts=())


def test_deadline_follows_max_seconds() -> None:
    # max_seconds is CPU time in the bridge; its wall-clock backstop is 3 times that
    assert game_deadline({}) == 3 * 600 + bridge_mod.WATCHDOG_GRACE_S
    assert game_deadline({"rules": {"max_seconds": 60}}) == 3 * 60 + bridge_mod.WATCHDOG_GRACE_S


def test_hung_bridge_is_killed_and_restarted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bridge_mod, "WATCHDOG_GRACE_S", 0)
    monkeypatch.setattr(bridge_mod, "WALL_BACKSTOP", 1)
    marker = tmp_path / "hung-once"
    # the first JVM reads the game and never answers (shell builtins only, so killing it closes stdout);
    # the one started after it plays normally
    body = (
        f"{READY}\nread line\nif [ ! -e {marker} ]; then touch {marker}; read never; fi\n{RESULT}\nread line"
    )
    b = Bridge(fake_java(tmp_path, body))
    t0 = time.monotonic()
    with pytest.raises(BridgeError, match=r"did not finish within 1 s, so its bridge was restarted"):
        b.run_game({"rules": {"max_seconds": 1}})
    assert time.monotonic() - t0 < 10
    assert b.run_game({"rules": {"max_seconds": 1}})["end_reason"] == "win"
    b.close()


def test_a_game_that_answers_in_time_is_not_killed(tmp_path: Path) -> None:
    b = Bridge(fake_java(tmp_path, f"{READY}\nread line\n{RESULT}\nread line\n{RESULT}\nread line"))
    assert b.run_game({"rules": {"max_seconds": 1}})["end_reason"] == "win"
    assert b.alive()
    b.close()


def test_abort_kills_the_game_in_progress_at_once(tmp_path: Path) -> None:
    import threading

    marker = tmp_path / "hung-once"
    body = (
        f"{READY}\nread line\nif [ ! -e {marker} ]; then touch {marker}; read never; fi\n{RESULT}\nread line"
    )
    b = Bridge(fake_java(tmp_path, body))
    threading.Timer(0.5, b.abort).start()
    t0 = time.monotonic()
    with pytest.raises(BridgeError, match=r"^stopped: the run was cancelled"):
        b.run_game({"rules": {"max_seconds": 600}})
    assert time.monotonic() - t0 < 10
    # the abort is spent: the next game gets a fresh JVM and plays normally
    assert b.run_game({"rules": {"max_seconds": 600}})["end_reason"] == "win"
    b.close()


def test_default_java_opts_use_the_parallel_collector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MTGSIM_BRIDGE_JAR", "x.jar")
    monkeypatch.setenv("MTGSIM_FORGE_ASSETS", "assets")
    monkeypatch.delenv("MTGSIM_JAVA_OPTS", raising=False)
    assert BridgeConfig.from_env().java_opts == DEFAULT_JAVA_OPTS
    assert "-XX:+UseParallelGC" in DEFAULT_JAVA_OPTS and "-XX:ParallelGCThreads=1" in DEFAULT_JAVA_OPTS
    monkeypatch.setenv("MTGSIM_JAVA_OPTS", "-Xmx4g")
    assert BridgeConfig.from_env().java_opts == ("-Xmx4g",)
