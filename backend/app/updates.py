"""The app updates itself from GitHub Releases.

On start (and every few hours) the app asks GitHub for the newest release. If it's newer than this copy:

- The Windows installer copy (installed by ``MTG-Sim-Setup-<version>.exe``) downloads the new installer.
  When the app closes, it runs that installer with a progress window and no questions; "Restart now" does
  the same and starts the new version afterwards.
- The Linux AppImage downloads the new AppImage. When the app closes, it replaces the AppImage file it
  runs from (same name and place, so shortcuts keep working); "Restart now" then starts it.
- Any other copy (a source checkout, the unpacked zip or tar.gz) only shows that a new version is out,
  with a link to the release.

Downloads are checked against the SHA-256 digest GitHub lists for each release file (or its size, for files
without one). Decks and runs live in the data folder, which updates never touch.

Updates are off for development and CI builds (versions with a ``-`` suffix), when ``MTGSIM_UPDATES=0``,
and, for the download and install, when "Update automatically" is off on the Settings page.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger("mtgsim.updates")

CHECK_EVERY_S = 6 * 3600
# Environment variables the app sets for itself from its own folder (``app.bundle.bundle_env``) or that
# the AppImage runtime sets; a restarted app must find its own, not the old copy's.
OWN_ENV = ("MTGSIM_BRIDGE_JAR", "MTGSIM_FORGE_ASSETS", "MTGSIM_JAVA", "MTGSIM_WEB_DIR")
APPIMAGE_ENV = ("APPDIR", "APPIMAGE", "ARGV0", "OWD")
# Windows process flags: no console, own process group, and outside the app's job object, so closing the
# app (which stops everything in its job) doesn't stop the installer.
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def version_key(v: str) -> tuple[int, ...]:
    """``"v0.2.1"`` -> ``(0, 2, 1)``. A leading v or V and any ``-suffix`` are ignored."""
    core = re.sub(r"^[vV]", "", v.strip()).split("-")[0].split("+")[0]
    parts = [int(p) if p.isdigit() else 0 for p in core.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def newer(latest: str, current: str) -> bool:
    return version_key(latest) > version_key(current)


def updates_allowed(version: str, environ: Mapping[str, str]) -> bool:
    """Development (``0.0.0-dev``) and CI (``0.0.0-ci.abc1234``) builds never update."""
    return "-" not in version and environ.get("MTGSIM_UPDATES", "1") not in ("0", "false", "no", "off")


@dataclass(frozen=True)
class Install:
    """How this copy of the app was installed, which decides how it updates."""

    kind: str  # "windows" (the installer) or "appimage"
    asset: re.Pattern[str]  # the release file that updates it
    target: Path  # the installed folder (Windows) or the AppImage file (Linux)


def detect_install(
    executable: str | None = None, environ: Mapping[str, str] | None = None, platform: str | None = None
) -> Install | None:
    """The installer copy on Windows (its folder has Inno Setup's uninstaller next to ``python``), or a
    running AppImage on Linux (the AppImage runtime sets ``APPIMAGE``) in a folder the user can write to.
    None for anything else."""
    from app.bundle import bundle_root

    environ = os.environ if environ is None else environ
    platform = platform or sys.platform
    if platform == "win32":
        root = bundle_root(Path(executable or sys.executable))
        if root is not None and (root / "unins000.exe").is_file():
            return Install("windows", re.compile(r"^MTG-Sim-Setup-.+\.exe$"), root)
        return None
    if platform.startswith("linux") and environ.get("APPIMAGE"):
        target = Path(environ["APPIMAGE"])
        if target.is_file() and os.access(target.parent, os.W_OK):
            return Install("appimage", re.compile(r"^MTG-Sim-.+-x86_64\.AppImage$"), target)
    return None


@dataclass(frozen=True)
class Release:
    tag: str
    url: str  # the release page
    asset_name: str | None = None
    asset_url: str | None = None
    size: int | None = None
    sha256: str | None = None

    @property
    def version(self) -> str:
        return re.sub(r"^[vV]", "", self.tag)


def parse_release(data: Mapping[str, Any], install: Install | None) -> Release | None:
    tag, url = data.get("tag_name"), data.get("html_url")
    if not isinstance(tag, str) or not isinstance(url, str) or data.get("draft") or data.get("prerelease"):
        return None
    if install is not None:
        for a in data.get("assets") or []:
            name = a.get("name")
            if isinstance(name, str) and install.asset.match(name) and a.get("browser_download_url"):
                digest = a.get("digest")
                sha = (
                    digest.split(":", 1)[1]
                    if isinstance(digest, str) and digest.startswith("sha256:")
                    else None
                )
                return Release(tag, url, name, a["browser_download_url"], a.get("size"), sha)
    return Release(tag, url)


def fetch_latest(repo: str) -> dict[str, Any]:
    r = httpx.get(
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "mtg-sim"},
        timeout=20,
        follow_redirects=True,
    )
    r.raise_for_status()
    data: dict[str, Any] = r.json()
    return data


def download_file(url: str, dest: Path, on_progress: Callable[[int, int | None], None]) -> None:
    with httpx.stream("GET", url, headers={"User-Agent": "mtg-sim"}, timeout=60, follow_redirects=True) as r:
        r.raise_for_status()
        total = int(r.headers["content-length"]) if r.headers.get("content-length") else None
        done = 0
        with dest.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                done += len(chunk)
                on_progress(done, total)


def file_matches(path: Path, release: Release) -> bool:
    """Whether a downloaded file is the release's file: its SHA-256, or its size if GitHub lists no digest."""
    if not path.is_file():
        return False
    if release.size is not None and path.stat().st_size != release.size:
        return False
    if release.sha256:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest() == release.sha256.lower()
    return release.size is not None


def relaunch_env(environ: Mapping[str, str], own: Mapping[str, str]) -> dict[str, str]:
    """The environment for the updated app: without the paths this copy set for itself (``own``) and
    without the old AppImage's variables, so the new version finds its own pieces."""
    env = dict(environ)
    for key, value in own.items():
        if env.get(key) == value:
            env.pop(key)
    for key in APPIMAGE_ENV:
        env.pop(key, None)
    return env


class Updater:
    """Checks for, downloads and installs new versions. ``status()`` feeds the banner and Settings page."""

    def __init__(
        self,
        home: Path,
        version: str,
        repo: str,
        *,
        auto: Callable[[], bool],
        install: Install | None = None,
        allowed: bool = True,
        fetch: Callable[[str], Mapping[str, Any]] = fetch_latest,
        download: Callable[[str, Path, Callable[[int, int | None], None]], None] = download_file,
    ) -> None:
        self.folder = home / "updates"
        self.version = version
        self.repo = repo
        self.auto = auto
        self.install = install
        self.allowed = allowed
        self._fetch = fetch
        self._download = download
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.latest: Release | None = None
        self.state = "idle"  # idle, checking, downloading, ready, error
        self.progress: float | None = None
        self.error: str | None = None
        self.checked_at: float | None = None
        self.restart = False  # "Restart now": install, then start the new version

    # -- checking and downloading -------------------------------------------------------------------

    @property
    def available(self) -> bool:
        return self.latest is not None and newer(self.latest.tag, self.version)

    @property
    def can_install(self) -> bool:
        return self.install is not None and self.latest is not None and self.latest.asset_url is not None

    @property
    def file(self) -> Path | None:
        if self.latest is None or self.latest.asset_name is None:
            return None
        return self.folder / self.latest.asset_name

    def start(self) -> None:
        """Check now and every few hours, in the background."""
        if not self.allowed or self._thread is not None:
            return

        def loop() -> None:
            while not self._stop.is_set():
                self.check()
                self._stop.wait(CHECK_EVERY_S)

        self._thread = threading.Thread(target=loop, name="mtgsim updates", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def check(self) -> None:
        """Ask GitHub for the newest release; download it if it's newer and updating automatically is on."""
        if not self.allowed:
            return
        with self._lock:
            if self.state in ("checking", "downloading"):
                return
            self.state, self.error = "checking", None
        try:
            release = parse_release(self._fetch(self.repo), self.install)
        except Exception as e:
            log.info("couldn't check for updates: %s", e)
            with self._lock:  # offline is normal; say nothing unless an update was under way
                self.state = "ready" if self._ready_file() else "idle"
            return
        with self._lock:
            self.latest = release
            self.checked_at = time.time()
            self.state = "idle"
        self._tidy()
        if not self.available or not self.can_install:
            return
        if self._ready_file():
            with self._lock:
                self.state = "ready"
            return
        if self.auto():
            self.download()

    def _ready_file(self) -> bool:
        f = self.file
        return self.latest is not None and f is not None and self.available and file_matches(f, self.latest)

    def _tidy(self) -> None:
        """Delete downloads other than the newest release's file (old installers, interrupted downloads)."""
        if not self.folder.is_dir():
            return
        keep = self.file.name if self.available and self.file is not None else None
        for f in self.folder.iterdir():
            if f.name != keep:
                with contextlib.suppress(OSError):
                    f.unlink() if f.is_file() else shutil.rmtree(f)

    def download(self) -> bool:
        """Download the newest release's file in the background. Returns whether a download started."""
        with self._lock:
            if self.state == "downloading" or not self.available or not self.can_install:
                return False
            self.state, self.error, self.progress = "downloading", None, 0.0
        threading.Thread(target=self._download_now, name="mtgsim update download", daemon=True).start()
        return True

    def _download_now(self) -> None:
        release, dest = self.latest, self.file
        assert release is not None and release.asset_url is not None and dest is not None
        part = dest.with_name(dest.name + ".part")

        def progress(done: int, total: int | None) -> None:
            total = total or release.size
            self.progress = done / total if total else None

        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            if not file_matches(dest, release):
                self._download(release.asset_url, part, progress)
                if not file_matches(part, release):
                    raise ValueError("the download doesn't match the release (damaged or incomplete)")
                part.replace(dest)
            with self._lock:
                self.state, self.progress = "ready", 1.0
            log.info("version %s is downloaded and installs when the app closes", release.version)
        except Exception as e:
            log.warning("the update didn't download: %s", e)
            part.unlink(missing_ok=True)
            with self._lock:
                self.state, self.error, self.progress = "error", str(e), None

    def status(self) -> dict[str, Any]:
        latest = self.latest if self.available else None
        return {
            "enabled": self.allowed,
            "auto": self.auto(),
            "available": latest is not None,
            "version": latest.version if latest else None,
            "url": latest.url if latest else None,
            "can_install": self.can_install and latest is not None,
            "kind": self.install.kind if self.install else None,
            "state": self.state,
            "progress": self.progress,
            "error": self.error,
            "checked_at": self.checked_at,
        }

    # -- installing -----------------------------------------------------------------------------------

    def install_on_exit(self) -> bool:
        """Whether closing the app now installs the update: one is downloaded, and either the user asked
        for it ("Restart now") or updates are automatic."""
        return self.state == "ready" and self.install is not None and (self.restart or self.auto())

    def apply(self, own_env: Mapping[str, str], environ: Mapping[str, str] | None = None) -> bool:
        """Install the downloaded update, after the app has stopped its server and engines. On "Restart now"
        the new version starts afterwards. Returns whether the update was started."""
        if not self.install_on_exit():
            return False
        install, src = self.install, self.file
        assert install is not None and src is not None
        env = relaunch_env(os.environ if environ is None else environ, own_env)
        try:
            if install.kind == "windows":
                run_installer(src, self.restart, env)
            else:
                replace_appimage(src, install.target)
                if self.restart:
                    start_appimage(install.target, env)
            log.info("installing version %s", self.latest.version if self.latest else "?")
            return True
        except Exception:
            log.exception(
                "the update couldn't be installed; download it from %s", self.latest and self.latest.url
            )
            return False


def run_installer(installer: Path, relaunch: bool, env: Mapping[str, str]) -> None:
    """Run the Inno Setup installer over this copy: a progress window, no questions, the app's files
    closed if any are still open, and the new version started if ``relaunch``."""
    args = [
        str(installer),
        "/SILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/CURRENTUSER",
        "/CLOSEAPPLICATIONS",
    ]
    if relaunch:
        args.append("/relaunch=1")
    flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(args, env=dict(env), creationflags=flags | CREATE_BREAKAWAY_FROM_JOB, close_fds=True)
    except OSError:
        # the job doesn't allow leaving it; let it go so the installer outlives the app
        from app.launcher import release_children

        release_children()
        subprocess.Popen(args, env=dict(env), creationflags=flags, close_fds=True)


def replace_appimage(new: Path, target: Path) -> None:
    """Put the new AppImage where the running one is. The running copy keeps working: its file stays open
    until it exits, and Linux lets a file be replaced while it's open."""
    tmp = target.with_name(f".{target.name}.update")
    shutil.copyfile(new, tmp)
    tmp.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    os.replace(tmp, target)
    new.unlink(missing_ok=True)


def start_appimage(target: Path, env: Mapping[str, str]) -> None:
    args = [str(target)]
    if "appimage_extracted" in os.environ.get("APPDIR", ""):  # started without FUSE
        args.append("--appimage-extract-and-run")
    subprocess.Popen(
        args,
        env=dict(env),
        cwd=str(target.parent),
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
