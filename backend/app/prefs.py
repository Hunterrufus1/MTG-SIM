"""Choices made on the Settings page, kept in ``settings.json`` in the data folder."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from app.config import Settings, suggested_engines

MAX_ENGINES = 64
_lock = threading.Lock()


def _path(home: Path) -> Path:
    return home / "settings.json"


def load(home: Path) -> dict[str, Any]:
    try:
        data = json.loads(_path(home).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(home: Path, changes: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        data = {**load(home), **changes}
        home.mkdir(parents=True, exist_ok=True)
        tmp = _path(home).with_suffix(".json.part")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(_path(home))
        return data


def engine_count(cfg: Settings) -> int:
    """Games played at once: ``MTGSIM_BRIDGES`` if set, else the Settings page's choice, else what the
    machine's cores and memory allow."""
    if cfg.engines:
        return max(1, cfg.engines)
    chosen = load(cfg.home).get("engines")
    if isinstance(chosen, int) and chosen >= 1:
        return min(chosen, MAX_ENGINES)
    return suggested_engines()


def auto_update(cfg: Settings) -> bool:
    """Whether new versions download by themselves and install when the app closes (the default)."""
    return load(cfg.home).get("auto_update") is not False
