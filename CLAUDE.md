# CLAUDE.md

Commander simulator wrapping Forge. Build plan phases: 0 Forge spike (done), 1 CLI proof of concept (done), 2 web (done), 3 spectate/replay, 4 deck-aware AI, 5 go live as a downloadable app for Windows and Linux (this), 6 play mode.

## Working rules
- One phase at a time; acceptance checks pass before the next phase.
- Where the plan disagrees with Forge's code, trust the code and record it in `docs/forge-notes.md`.
- Never send hidden information to a page. Filter game state on the server. (Event logs and board snapshots include hands; they stay server-side, and the replay shows hands only when the user asks.)
- Log every bug, bad AI play or sim gap you find in `docs/known-issues.md` when you find it, and move it to Fixed (with the commit or PR) when it's resolved.
- Budget is near zero, and the app runs on each user's own computer (no hosted site, accounts or email; John, 2026-12-13). Keep the download self-contained and free: SQLite, local disk, nothing that needs a server. Ask before adding a paid service or changing the licence (GPL-3.0).
- Tests alongside code. Every stat and every AI change needs a test. Every AI change bumps `AI_VERSION` in `backend/app/runs/batch.py`.

## Layout
- `forge/FORGE_COMMIT`, `forge/patches/`: pinned Forge plus our patches (commander damage threshold, free first mulligan, fixed starting player; deterministic forced attackers; derived AI profiles for per-deck settings such as a forced deck type; commander strategies set by the AI profile, for deck themes; threat scoring for attacks, removal and counterspells; crack-back, off by default; Commander mulligans by lands and a plan; spell timing, sorcery-speed spells before instant-speed interaction; look-ahead for a pod, opponents averaged and tribal not aggro; -1/-1 counter card scripts marked as curses; token ETBs that count to 0 no longer stop a creature being cast; sacrifice for a token sized by the sacrificed creature, such as Geralf; faster tap/untap replacement checks and triple-block search for big boards; blink: a commander waiting in exile for its return stays there, and cards tagged "blink" are blinked first; runs of identical triggers resolve without a priority round between them, and the AI's land checks are cached; the AI skips other players' cards that can't offer it anything; a Commander storm turn, storm cards and rituals kept for one big turn, combat storm cards before the attack; creatures, artifacts and enchantments the scripts mark AI-unplayable cast like other cards; sacrifice outlets used to finish a player; Windfall and Past in Flames cast when they pay off; card logic for spells whose own AI never says yes, such as Creative Technique and Surge to Victory; abilities sized by the permanent their cost sacrifices or the card it discards or exiles, such as Jarad, Golgari Lich Lord and Pyromancy; on wide boards the AI decides which creatures can attack in about 16 crack-back predictions; a token cap, rule `token_cap` (300 permanents), so Scute Swarm can't grow past what a turn can finish).
- `engine-bridge/`: Java 17 / Maven. `BridgeMain` (JSON lines on stdin/stdout), `GameRunner`, `PuzzleRunner`, `EventLogger`, `RulesConfig`, `RoundCounter`, `DeckHints` (deck themes and card tags as per-card AI settings), `CpuClock` (game limits count CPU time).
- `backend/app/`: Python 3.12. `decks/` parser, validation and Moxfield/Archidekt import, `cards/` Scryfall sync and Forge's AI-unplayable cards (`forge_ai.py`), `engine/` bridge client and pool, `runs/` rules presets, seat rotation, batches, report builder, public play log, replay boards and DB store, `stats/` report, blunder detector and AI blind spots (`blindspots.py`), `puzzles/` harness, `api/` FastAPI routes (`local.py`: status, settings, card update, quit), `workers/` the in-app run queue (`local.py`) and the run job, `models/` SQLAlchemy, `migrations/` Alembic, `config.py` (all `MTGSIM_*` env vars and the data folder), `prefs.py` (Settings page choices), `launcher.py` (`mtgsim app`), `window.py` (the app window), `updates.py` (the app updating itself from GitHub Releases), `bundle.py` (entry point of the download), `cli.py`.
- `packaging/` builds the download: `build.py` assembles the app folder (launchers and README in `templates/`, icon from `make_icon.py`), `windows/mtg-sim.iss` makes the Windows installer, `linux/build-appimage.sh` the AppImage. `.github/workflows/release.yml` builds, installs and tests both and publishes them for `v*` tags. `scripts/api_smoke.py` (end-to-end check through the app's API).
- `web/`: Next.js 15 (App Router, TypeScript, Tailwind 4), built as static files (`out/`) that the app serves. Pages for one deck, run or game take the id from the query string (`lib/links.ts`). Client pages call `/api/*` through `lib/api.ts`; `components/report.tsx` draws the report (colours from the validated palette in `app/globals.css`). `e2e/smoke.mjs` is the Playwright smoke test (desktop and 375 px).
- `docs/releases.md` (the download, how it runs, making a release), `docs/roadmap.md` (phases and later items), `docs/known-issues.md`.
- `data/decks/` sample decks (Forge precons; all eight are the archetype benchmark, the first four the pod), `data/puzzles/` AI puzzles plus `baseline.json`.

## Setup
```bash
scripts/build-forge.sh                       # clones Forge at the pinned commit into .forge, applies patches, mvn install (~8 min)
(cd engine-bridge && MTGSIM_FORGE_ASSETS=$PWD/../.forge/forge-gui mvn -B package)   # builds target/engine-bridge.jar, runs JUnit
cd backend && python3.12 -m venv .venv && .venv/bin/pip install -e '.[dev]'
export MTGSIM_FORGE_ASSETS=$PWD/../.forge/forge-gui MTGSIM_BRIDGE_JAR=$PWD/../engine-bridge/target/engine-bridge.jar
(cd ../web && npm ci && npm run build)       # static web build in web/out
```

## Run
- Batch: `mtgsim run --decks a.txt b.txt c.txt d.txt --games 100 --rules standard [--seed N] [--workers N] [--set commander_damage=0]`. Writes `runs/run-<seed>/` (run.json, results.jsonl, games/*.jsonl.gz, report.json).
- Benchmark: `mtgsim benchmark [--games 200] [--mc | --mc-one-seat] [--compare data/benchmarks/<old>.json]` plays the fixed pod (four sample decks, fixed seed, standard rules) and writes blunders per 100 turns per deck and per Forge archetype plus seconds per game. Judge every AI change against the baselines in `data/benchmarks/`.
- Archetype benchmark: `mtgsim benchmark --archetypes [--games-per-pair 6] [--compare data/benchmarks/archetypes-<old>.json]` plays a 1v1 round robin of eight Forge precons of different archetypes (`runs/archetypes.py`: the four samples plus `storm` (Goblin Storm), `spells` (Prismari Performance), `blink` (Phantom Premonition) and `reanimator` (Revival Trance) in `data/decks/`) and writes each deck's win rate, non-combat wins and play numbers (spells per turn, unused lands, castable cards held, storm cards cast first in the turn) plus the spread of win rates. An AI change for one archetype should narrow the spread without hurting the others.
- Puzzles: `mtgsim puzzles --dir ../data/puzzles --baseline ../data/puzzles/baseline.json`.
- App: `MTGSIM_WEB_DIR=$PWD/../web/out mtgsim app [--window app|browser|none] [--port 8765]`. The installed app updates itself from GitHub Releases (off for `-dev`/`-ci` versions and with `MTGSIM_UPDATES=0`). Data goes to `MTGSIM_HOME` (default `%LOCALAPPDATA%\mtg-sim`, `~/.local/share/mtg-sim`; set it to a scratch folder when testing). The first start downloads the card data; runs play on a background thread with `MTGSIM_BRIDGES` engines (default: the Settings page's choice, else what the cores and memory allow).
- Cards: `mtgsim cards sync` (the app does this itself on first launch; downloads Scryfall oracle cards, `--file` to use a local copy, then the unique-artwork file for renamed printings such as Secret Lair, `--aliases-file` / `--no-aliases`). Deck names are rewritten to oracle names on parse and save. Then `run` validates banned list and colour identity.
- Migrations: the app applies them on start; by hand `cd backend && alembic upgrade head` (uses `MTGSIM_HOME`'s database, or `MTGSIM_DATABASE_URL`).
- Web development: `cd web && npm ci && npm run dev` (port 3000) proxies `/api/*` to `MTGSIM_API_URL` (default `http://127.0.0.1:8765/api`, a running `mtgsim app --window none`).
- End-to-end: `python scripts/api_smoke.py --app http://127.0.0.1:8765 --games 10` against a running app.
- Download: `python packaging/build.py --python <standalone python> --java <JRE> --jar engine-bridge/target/engine-bridge.jar --forge-res .forge/forge-gui/res --web web/out --version X` (see `docs/releases.md`).

## Tests
- Python: `cd backend && ruff check . && ruff format --check . && mypy && pytest -q` (engine tests skip without the env vars; `pytest -m engine` runs them). API tests use in-memory SQLite and a fake engine pool (`tests/conftest.py`); CI also checks the migrations on SQLite (`alembic upgrade head && alembic downgrade base && alembic upgrade head && alembic check`).
- Web: `cd web && npm run lint && npm run typecheck && npx prettier --check "app/**/*.tsx" "components/**/*.tsx" "lib/**/*.ts" && npm run build`. Browser smoke test against a running app: `node e2e/smoke.mjs --base http://127.0.0.1:8765 [--report RUN_ID]`; it fails if any page scrolls sideways at 375 px.
- Java: `cd engine-bridge && MTGSIM_FORGE_ASSETS=... mvn -B package` (EngineTest plays real games; skipped without assets).
- After a failure, re-run only what failed while fixing it.

## Conventions
- Python: ruff (line length 110), mypy strict, pytest. Java: Maven, JUnit 5, Java 17. Web: ESLint, Prettier (print width 120), every page usable at 375 px with 44 px touch targets.
- Rounds, not Forge turns: `turn` in events and `win_round` count each player's turn once. The turn cap draws when the starting player's Nth turn begins.
- API: the app serves the pages and the API (`/api/*`) from one server on 127.0.0.1, with no sign-in: every request acts as the one local user (`deps.local_user`), and the server refuses other `Host` headers and cross-site writes. Routes still load data through `own_*` helpers that 404 other users' rows. Raw game event logs include hands, so no route returns them; `/runs/{id}/games/{n}/log` returns only the public play log from `runs/playlog.py`, which whitelists what every player could see. `/games/{n}/replay` and `/games/{n}/live` add the board at each log line from `runs/replay.py` (hands as counts; `?hands=true` shows them). Live games are read from `games/NNNN.live.jsonl`, which the batch writes while a game plays and deletes when its `.jsonl.gz` is saved.
- New tables or columns need an Alembic migration (`alembic revision --autogenerate`), checked by `alembic check` in CI.
- Seat 0 always takes the first turn; the backend rotates `seat_order` (Williams design) to balance seats.
- Forge threads must be named `Game...`: Forge runs state changes inline only on threads with that prefix.
