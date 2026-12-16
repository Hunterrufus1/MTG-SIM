"""``mtgsim app``: what the downloaded app's launcher runs.

Brings the database up to date, starts the web server on this computer only, opens the browser, and on
first launch downloads the card data. Closing the window it runs in (or Ctrl+C) stops it; runs that were
playing resume from their last saved game next time.
"""

from __future__ import annotations

import logging
import os
import socket
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler

import httpx
from sqlalchemy.orm import Session

from app import __version__
from app.config import Settings

log = logging.getLogger("mtgsim")
HOST = "127.0.0.1"


def setup_logging(cfg: Settings) -> None:
    logs = cfg.home / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s")
    file = RotatingFileHandler(logs / "app.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    file.setFormatter(fmt)
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(message)s"))
    console.setLevel(logging.INFO)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(file)
    root.addHandler(console)


def already_running(port: int) -> bool:
    """Whether mtg-sim already answers on this port (the user started it twice)."""
    try:
        r = httpx.get(f"http://{HOST}:{port}/api/health", timeout=2)
        return r.status_code == 200 and r.json().get("app") == "mtg-sim"
    except (httpx.HTTPError, ValueError):
        return False


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((HOST, port))
        except OSError:
            return False
    return True


def pick_port(preferred: int) -> int:
    for port in range(preferred, preferred + 20):
        if port_free(port):
            return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOST, 0))
        return int(s.getsockname()[1])


def kill_children_with_app() -> None:
    """On Windows, put the app in a job object, so closing its window also stops the game engines (Java
    processes) it started. Linux and macOS engines stop on their own when the app's pipe to them closes."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined,unused-ignore]

        class BasicLimits(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IoCounters(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BasicLimits),
                ("IoInfo", IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        job = kernel32.CreateJobObjectW(None, None)
        info = ExtendedLimits()
        # KILL_ON_JOB_CLOSE, and BREAKAWAY_OK so the updater's installer can be started outside the job
        info.BasicLimitInformation.LimitFlags = 0x2000 | 0x0800
        kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
        kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess())
        globals()["_job_handle"] = job  # keep it open for the app's whole life
        globals()["_job_limits"] = ExtendedLimits
    except Exception:
        log.warning("couldn't tie the engines to the app window; close leftover java processes yourself")


def release_children() -> None:
    """Let processes started from now on outlive the app (for the update installer, if it can't leave the
    job itself). The engines are stopped by then."""
    job, limits = globals().get("_job_handle"), globals().get("_job_limits")
    if job is None or limits is None or sys.platform != "win32":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined,unused-ignore]
        info = limits()  # all zero: no limits
        kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    except Exception:
        log.warning("couldn't let the update installer outlive the app")


def wait_until_up(url: str, seconds: float = 60) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{url}api/health", timeout=1).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    return False


def run(cfg: Settings, port: int | None = None, window: str = "app") -> int:
    """``window``: "app" (its own window, falling back to a browser tab), "browser" (a browser tab) or
    "none" (serve only, for scripts and tests)."""
    import uvicorn

    from app import window as win
    from app.api.deps import local_user
    from app.api.main import create_local_app
    from app.migrate import upgrade
    from app.models.base import make_engine

    if sys.stdout is None or sys.stderr is None:  # pythonw.exe on Windows: no console
        devnull = open(os.devnull, "w")  # noqa: SIM115
        sys.stdout = sys.stdout or devnull
        sys.stderr = sys.stderr or devnull
    cfg.home.mkdir(parents=True, exist_ok=True)
    setup_logging(cfg)
    port = port or cfg.port
    if already_running(port):
        url = f"http://{HOST}:{port}/"
        print(f"mtg-sim is already running at {url}")
        if window != "none":
            webbrowser.open(url)
        return 0
    port = pick_port(port)
    url = f"http://{HOST}:{port}/"
    log.info("mtg-sim %s: data folder %s", __version__, cfg.home)
    upgrade(cfg.database_url)
    with Session(make_engine(cfg.database_url)) as s:
        local_user(s)
    kill_children_with_app()
    app = create_local_app(cfg)
    if cfg.web_dir is None:
        log.warning("MTGSIM_WEB_DIR isn't set, so only the API is served (under /api)")
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, log_level="warning"))

    def quit_app() -> None:
        server.should_exit = True
        win.close()

    app.state.api.state.quit = quit_app

    def serve() -> int:
        if window == "none":
            print(f"mtg-sim is running at {url} (Ctrl+C stops it)")
            server.run()
            return 0
        thread = threading.Thread(target=server.run, name="web server", daemon=True)
        thread.start()
        if not wait_until_up(url):
            log.error("the app didn't start; see %s", cfg.home / "logs" / "app.log")
            return 1
        if window == "app" and win.show(url, cfg.home):
            server.should_exit = True  # the window was closed
            thread.join(20)
            return 0
        if window == "browser":
            webbrowser.open(url)
        print(f"\n  mtg-sim is running at {url}")
        print("  Keep this window open while you use it; close it (or press Ctrl+C) to stop.\n")
        try:
            while thread.is_alive():
                thread.join(0.5)
        except KeyboardInterrupt:
            server.should_exit = True
            thread.join(20)
        return 0

    try:
        return serve()
    finally:
        install_update(app.state.api.state.updater)


def install_update(updater: object) -> None:
    """After the server and engines have stopped: install a downloaded update, if there is one."""
    from app.bundle import bundle_env, bundle_root
    from app.updates import Updater

    if not isinstance(updater, Updater):
        return
    updater.stop()
    root = bundle_root()
    if updater.apply(bundle_env(root) if root is not None else {}):
        print(f"Installing mtg-sim {updater.latest.version if updater.latest else ''}…")
