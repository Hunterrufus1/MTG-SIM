"""Why a bridge died shows up in the error, using a fake ``java`` that exits on start."""

import stat
from pathlib import Path

import pytest

from app.engine.bridge import Bridge, BridgeConfig, BridgeError, stderr_tail


def fake_java(tmp_path: Path, body: str) -> BridgeConfig:
    script = tmp_path / "java"
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return BridgeConfig(jar=tmp_path / "x.jar", forge_assets=tmp_path, java=str(script), java_opts=())


def test_killed_bridge_says_out_of_memory(tmp_path: Path) -> None:
    body = "echo 'The card X was not assigned to any set.' >&2\necho 'loading' >&2\nkill -9 $$"
    cfg = fake_java(tmp_path, body)
    with pytest.raises(BridgeError, match=r"code (137|-9)\): killed, most likely out of memory.*loading"):
        Bridge(cfg, tmp_path / "bridge-0.log")


def test_java_error_shows_its_last_lines(tmp_path: Path) -> None:
    cfg = fake_java(tmp_path, "echo 'Error: Unable to access jarfile x.jar' >&2\nexit 1")
    with pytest.raises(BridgeError) as e:
        Bridge(cfg, tmp_path / "bridge-0.log")
    assert "code 1" in str(e.value) and "Unable to access jarfile" in str(e.value)


def test_stderr_tail_skips_card_loading_noise(tmp_path: Path) -> None:
    log = tmp_path / "b.log"
    lines = [f"line {i}" for i in range(10)] + ["The card Y was not assigned to any set. Adding it..."]
    log.write_text("\n".join(lines))
    assert stderr_tail(log, lines=2) == "line 8 | line 9"
    assert stderr_tail(tmp_path / "missing.log") == ""
    assert stderr_tail(None) == ""


def test_pool_retries_a_bridge_that_dies_on_start(tmp_path: Path) -> None:
    from app.engine.bridge import BridgePool

    marker = tmp_path / "tried"
    body = (
        f'if [ ! -e {marker} ]; then touch {marker}; echo "crash" >&2; kill -9 $$; fi\n'
        'echo \'{"type":"ready","engine_version":"fake"}\'\nread line'
    )
    pool = BridgePool(fake_java(tmp_path, body), 1)
    assert pool.engine_version == "fake"
    pool.close()


def test_pool_gives_up_after_two_failed_starts(tmp_path: Path) -> None:
    from app.engine.bridge import BridgePool

    with pytest.raises(BridgeError, match="killed"):
        BridgePool(fake_java(tmp_path, "kill -9 $$"), 1)
