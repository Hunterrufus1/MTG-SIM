"""Settings, read from environment variables. Everything is optional: the downloaded app sets none of them.

The app keeps its database, game logs and settings in one data folder (``MTGSIM_HOME``):
``%LOCALAPPDATA%\\mtg-sim`` on Windows, ``~/Library/Application Support/mtg-sim`` on macOS and
``$XDG_DATA_HOME/mtg-sim`` (``~/.local/share/mtg-sim``) on Linux.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DEFAULT_PORT = 8765
ENGINE_MEMORY_GB = 2.0  # one engine's Java heap is capped at 3 GB; most games use 1 to 1.5 GB
RESERVED_MEMORY_GB = 2.0  # left for the operating system, the browser and the app itself


def _int(name: str, default: int) -> int:
    v = os.environ.get(name)
    return int(v) if v else default


def cpu_count() -> int:
    """CPUs this process may use. ``os.sched_getaffinity`` is Linux-only."""
    getaff = getattr(os, "sched_getaffinity", None)
    if getaff is not None:
        return max(1, len(getaff(0)))
    return max(1, os.cpu_count() or 1)


def total_memory_gb() -> float | None:
    """The machine's physical memory, or None if it can't be read."""
    try:
        if sys.platform == "win32":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MemoryStatus()
            stat.dwLength = ctypes.sizeof(MemoryStatus)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                return None
            return float(stat.ullTotalPhys) / 2**30
        pages = os.sysconf("SC_PHYS_PAGES")
        size = os.sysconf("SC_PAGE_SIZE")
        return float(pages * size) / 2**30
    except (ValueError, OSError, AttributeError):
        return None


def suggested_engines(cpus: int | None = None, memory_gb: float | None = None) -> int:
    """How many games to play at once: one per CPU core, as many as the memory holds, at least one."""
    cpus = cpu_count() if cpus is None else cpus
    memory_gb = total_memory_gb() if memory_gb is None else memory_gb
    n = cpus
    if memory_gb is not None:
        n = min(n, int((memory_gb - RESERVED_MEMORY_GB) // ENGINE_MEMORY_GB))
    return max(1, n)


def default_home() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "mtg-sim"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "mtg-sim"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "mtg-sim"


@dataclass(frozen=True)
class Settings:
    home: Path  # the data folder
    database_url: str
    storage_dir: Path  # game logs, bridge logs
    web_dir: Path | None  # the built web app (static files); None serves the API only
    port: int
    engines: int | None  # games at once; None: the Settings page's choice, else suggested_engines()

    @classmethod
    def from_env(cls) -> Settings:
        home = Path(os.environ.get("MTGSIM_HOME") or default_home())
        storage = Path(os.environ.get("MTGSIM_STORAGE_DIR") or home / "storage")
        db = os.environ.get("MTGSIM_DATABASE_URL") or f"sqlite:///{(home / 'mtgsim.db').as_posix()}"
        web = os.environ.get("MTGSIM_WEB_DIR")
        engines = os.environ.get("MTGSIM_BRIDGES")
        return cls(
            home=home,
            database_url=db,
            storage_dir=storage,
            web_dir=Path(web) if web else None,
            port=_int("MTGSIM_PORT", DEFAULT_PORT),
            engines=int(engines) if engines else None,
        )


@lru_cache(maxsize=1)
def settings() -> Settings:
    return Settings.from_env()
