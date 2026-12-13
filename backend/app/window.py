"""The app's own window.

Tried in order, the first that works wins:
1. A native window from pywebview (Windows: the Edge WebView2 built into Windows 10 and 11).
2. An app-mode window from Chrome, Chromium, Edge or Brave: no tabs, no address bar, its own profile.
3. A tab in the default browser. The app then runs until it's closed with "Quit" on the Settings page
   or Ctrl+C in its terminal.

``show`` blocks until the window closes and returns True, or returns False at once for a browser tab.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import webbrowser
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger("mtgsim.window")

# Closes whichever window is open (set while one is), for "Quit" on the Settings page.
_close: list[Callable[[], None]] = []


def close() -> None:
    for fn in list(_close):
        try:
            fn()
        except Exception:
            log.exception("closing the window failed")


TITLE = "MTG Sim"
SIZE = (1280, 860)


def native_window(url: str, storage: Path) -> bool:
    try:
        import webview  # type: ignore[import-not-found,unused-ignore]
    except ImportError:
        return False
    try:
        win = webview.create_window(TITLE, url, width=SIZE[0], height=SIZE[1], min_size=(360, 480))
        storage.mkdir(parents=True, exist_ok=True)
        _close.append(win.destroy)
        try:
            webview.start(private_mode=False, storage_path=str(storage))
        finally:
            _close.clear()
        return True
    except Exception:
        log.exception("the built-in window couldn't open; trying an app-mode browser window")
        return False


def _chromium_candidates() -> list[str]:
    if sys.platform == "win32":
        roots = [os.environ.get(k) for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
        rel = [
            r"Microsoft\Edge\Application\msedge.exe",
            r"Google\Chrome\Application\chrome.exe",
            r"BraveSoftware\Brave-Browser\Application\brave.exe",
        ]
        return [str(Path(r) / p) for r in roots if r for p in rel]
    if sys.platform == "darwin":
        return [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        ]
    names = [
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "microsoft-edge",
        "microsoft-edge-stable",
        "brave-browser",
    ]
    return [p for n in names if (p := shutil.which(n))]


def find_chromium() -> str | None:
    for path in _chromium_candidates():
        if Path(path).is_file():
            return path
    return None


def app_mode_window(url: str, profile: Path) -> bool:
    browser = find_chromium()
    if browser is None:
        return False
    profile.mkdir(parents=True, exist_ok=True)
    cmd = [
        browser,
        f"--app={url}",
        # its own profile makes it its own browser process, which ends when the window closes
        f"--user-data-dir={profile}",
        f"--window-size={SIZE[0]},{SIZE[1]}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        log.exception("couldn't start %s", browser)
        return False
    _close.append(proc.terminate)
    try:
        proc.wait()
    finally:
        _close.clear()
    return True


def show(url: str, home: Path, native: bool = True) -> bool:
    if native and native_window(url, home / "window"):
        return True
    if app_mode_window(url, home / "window-profile"):
        return True
    webbrowser.open(url)
    return False
