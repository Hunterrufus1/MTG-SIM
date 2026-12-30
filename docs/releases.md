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

## Updates

Added 2026-12-16 (John: "have the app update itself"), in `backend/app/updates.py`. When the app starts,
and every 6 hours while it runs, it asks GitHub for the newest release (`releases/latest`, so drafts and
pre-releases are skipped). If that's newer than its own version:

| Copy | What happens |
| --- | --- |
| Windows, installed with the installer (its folder has `unins000.exe`) | Downloads `MTG-Sim-Setup-<new>.exe` into `updates/` in the data folder. When the app closes, it runs it with `/SILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER /CLOSEAPPLICATIONS`: a progress window and no questions. |
| Linux AppImage (the runtime sets `APPIMAGE`) in a folder the user can write to | Downloads the new AppImage into `updates/`. When the app closes, it replaces the AppImage file it ran from, keeping its name and place, so shortcuts still work. |
| Anything else (a source checkout, the zip or tar.gz folder, an AppImage in a read-only folder) | Shows "Version X is out" with a link to the release. |

- **Restart and update**, in the banner and on the Settings page, closes the app, installs and starts the
  new version (the installer's `/relaunch=1`, a `[Run]` entry in `mtg-sim.iss`; on Linux the app starts the
  new AppImage).
- Settings → Updates → **Update automatically** (on by default, `auto_update` in `settings.json`). Off,
  the app still checks, but downloads only on "Download update" and installs only on "Restart and update".
- Each download is checked against the SHA-256 digest GitHub lists for the release file (or its size if
  there is none) before it's used. A file that doesn't match is deleted and the banner says so.
- A run that's playing when the app closes picks up where it left off in the new version, as after any
  restart. Decks and runs are in the data folder, which an update never touches; the database is migrated
  when the new version starts.
- On Windows the installer runs outside the app's job object (`CREATE_BREAKAWAY_FROM_JOB`; the job allows
  it), so closing the app doesn't stop it. Files the app downloads itself carry no "downloaded from the
  internet" mark, so SmartScreen doesn't ask again.
- Off for development and CI builds (a version with a `-`, such as `0.0.0-dev` or `0.0.0-ci.abc1234`) and
  when `MTGSIM_UPDATES=0`. The "App downloads" workflow sets that for its test install, and on Windows runs
  the new installer over the installed copy the way the app does and checks that the app starts again.
- Copies of v0.1 predate this: they only show the "new version" banner, so their users install the next
  version by hand once, and it updates itself from then on.

## Making a release

1. Make sure CI and the "App downloads" workflow pass on `main`.
2. On GitHub: Releases → Draft a new release → tag `v0.1.0` (any `v*` or `V*` tag) on `main` → Publish. Or
   push the tag with git.
3. The "App downloads" workflow builds the installer and the AppImage, installs or starts each one and plays
   10 games through it, and attaches both to the release. Downloads need the repository to be public.

The app's version comes from the tag. Copies already installed update themselves (below), so publishing
the release is all it takes.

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

A run can also be any number of games up to 100,000, or have a time limit of 1 minute to 7 days. A run with
a time limit starts no new game once the time is up; the games being played finish and count, because
dropping them would leave out the longest games and skew the stats. The clock starts when the engines are up
and leaves out the time the app was closed (`runs.time_used_s`).
