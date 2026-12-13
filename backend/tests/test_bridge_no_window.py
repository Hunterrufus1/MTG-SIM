"""On Windows the app has no console, so each engine must start without opening a terminal window."""

import io
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from app.engine import bridge
from app.engine.bridge import Bridge, BridgeConfig


class FakeProc:
    def __init__(self) -> None:
        self.stdin = io.StringIO()
        self.stdout = io.StringIO(json.dumps({"type": "ready", "engine_version": "x"}) + "\n")

    def poll(self) -> None:
        return None


@pytest.mark.parametrize(("platform", "flags"), [("win32", 0x08000000), ("linux", 0)])
def test_engine_starts_without_a_console_window(
    platform: str, flags: int, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: dict[str, Any] = {}

    def popen(cmd: list[str], **kwargs: Any) -> FakeProc:
        seen.update(kwargs)
        return FakeProc()

    monkeypatch.setattr(bridge.sys, "platform", platform)
    monkeypatch.setattr(subprocess, "Popen", popen)
    Bridge(BridgeConfig(tmp_path / "bridge.jar", tmp_path))
    assert seen["creationflags"] == flags
