# The downloadable app and releases

Decided 2026-12-13 (John): instead of a hosted site, people download the app from GitHub Releases and run
everything on their own computer, in its own window. There are no accounts, email, push notifications or
share links, and nothing to host.

## What's in the download

Each release has one file per system:

- **Windows:** `MTG-Sim-Setup-<version>.exe`, an Inno Setup installer (`packaging/windows/mtg-sim.iss`). It
  installs for the current user, with no administrator prompt, into `%LOCALAPPDATA%\Programs\MTG Sim`. It
  adds Start menu shortcuts and, if ticked, a desktop shortcut that run `python\pythonw.exe -m app.bundle`,
  and registers an uninstaller. An upgrade replaces the app's folders; decks and runs (in the data folder)
  are never touched.
- **Linux:** `MTG-Sim-<version>-x86_64.AppImage`, one self-mounting file made by appimagetool
  (`packaging/linux/build-appimage.sh`). Its `AppRun` starts the bundled Python. It needs FUSE, which
  desktop distributions have; without it, `--appimage-extract-and-run` works.

Both wrap the same app folder that `packaging/build.py` assembles:

| Part | What | Size (unpacked) |
| --- | --- | --- |
| `python/` | a standalone Python 3.12 (python-build-standalone, via `uv python install`) with the backend installed | ~270 MB |
| `java/` | the Eclipse Temurin 17 JRE | ~130 MB |
| `engine/engine-bridge.jar` | the Forge engine bridge, Forge included | ~35 MB |
| `forge/res/` | Forge's card scripts and data, without adventure, quest, music, skins and other translations | ~160 MB |
| `web/` | the static web build | ~1 MB |
| `mtg-sim.ico`, `mtg-sim.png` | the icon (`packaging/make_icon.py`, the same design as the web icon) | |
| `decks/` | sample decks | |

Each download is roughly 200 to 270 MB.

## How it runs

The shortcut (or the AppImage's `AppRun`) runs `python -m app.bundle`, which points the app at the pieces in the folder and runs
`mtgsim app`:

1. Brings the SQLite database in the data folder up to date (Alembic migrations).
2. Starts one web server on `127.0.0.1` (port 8765, or the next free one) that serves the API under `/api`
   and the web pages at `/`. It refuses other `Host` headers and cross-site writes, since there's no
   sign-in.
3. Starts the run queue (a background thread; runs left unfinished last time are queued again) and, on
   first launch, the Scryfall card download.
4. Opens its window: pywebview (Edge WebView2) on Windows; an app-mode Chrome, Chromium or Edge window on
   Linux; otherwise a browser tab. Closing the window stops the engines and the server.

The data folder (`MTGSIM_HOME`) is `%LOCALAPPDATA%\mtg-sim` on Windows and `~/.local/share/mtg-sim` on
Linux: `mtgsim.db`, `storage/` (game logs), `logs/app.log` and `settings.json` (games at once).

## Making a release

1. Make sure CI and the "App downloads" workflow pass on `main`.
2. On GitHub: Releases → Draft a new release → tag `v0.1.0` (any `v*` or `V*` tag) on `main` → Publish. Or
   push the tag with git.
3. The "App downloads" workflow builds the installer and the AppImage, installs or starts each one and plays
   10 games through it, and attaches both to the release. Downloads need the repository to be public.

The app's version comes from the tag, and the app shows a banner when a newer release is out.

If a release has no downloads (its tag didn't start with v, or the build failed), run the workflow by hand:
Actions → App downloads → Run workflow on `main`, with the release's tag in "tag". It builds, tests and
attaches the downloads to that release.

## Capacity

A 4-player game takes about 30 to 45 s of one CPU core, so a 1,000-game run is 9 to 12 CPU-hours.
With 4 games at once (a 4-core computer with 16 GB):

| Run size | Time |
| --- | --- |
| 10 games | about 2 minutes |
| 100 games | about 15 to 20 minutes |
| 1,000 games | about 2.5 to 3.5 hours |
