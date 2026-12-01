# CLAUDE.md

Commander simulator wrapping Forge. Build plan phases: 0 Forge spike (done), 1 CLI proof of concept (done), 2 web (this), 3 spectate/replay, 4 deck-aware AI, 5 go live with a local runner, 6 play mode.

## Working rules
- One phase at a time; acceptance checks pass before the next phase.
- Where the plan disagrees with Forge's code, trust the code and record it in `docs/forge-notes.md`.
- Never send hidden information to a client. Filter game state on the server. (Event logs and board snapshots include hands; they are server-side only.)
- Log every bug, bad AI play or sim gap you find in `docs/known-issues.md` when you find it, and move it to Fixed (with the commit or PR) when it's resolved.
- Budget is near zero: prefer self-hosted or free-tier pieces (Postgres, Redis, local disk, plain SMTP, Web Push, Google sign-in). Ask before adding a paid service or changing the licence (GPL-3.0).
- Tests alongside code. Every stat and every AI change needs a test. Every AI change bumps `AI_VERSION` in `backend/app/runs/batch.py`.

## Layout
- `forge/FORGE_COMMIT`, `forge/patches/`: pinned Forge plus our patches (commander damage threshold, free first mulligan, fixed starting player; deterministic forced attackers; derived AI profiles for per-deck settings such as a forced deck type; commander strategies set by the AI profile, for deck themes; threat scoring for attacks, removal and counterspells; crack-back, off by default; Commander mulligans by lands and a plan; spell timing, sorcery-speed spells before instant-speed interaction; look-ahead for a pod, opponents averaged and tribal not aggro; -1/-1 counter card scripts marked as curses; token ETBs that count to 0 no longer stop a creature being cast).
- `engine-bridge/`: Java 17 / Maven. `BridgeMain` (JSON lines on stdin/stdout), `GameRunner`, `PuzzleRunner`, `EventLogger`, `RulesConfig`, `RoundCounter`, `DeckHints` (deck themes and card tags as per-card AI settings).
- `backend/app/`: Python 3.12. `decks/` parser, validation and Moxfield/Archidekt import, `cards/` Scryfall sync, `engine/` bridge client and pool, `runs/` rules presets, seat rotation, batches, report builder, public play log, replay boards and DB store, `stats/` report and blunder detector, `puzzles/` harness, `api/` FastAPI routes, `workers/` RQ queue and the run job, `notify/` SMTP email and Web Push, `models/` SQLAlchemy, `config.py` (all `MTGSIM_*` env vars), `cli.py`.
- `Dockerfile` (one image for API and worker, with Forge built in), `docker-compose.yml` (postgres, redis, mailpit, migrate, api, worker), `scripts/api_smoke.py` (end-to-end check through the API).
- `web/`: Next.js 15 (App Router, TypeScript, Tailwind 4). Client pages call `/api/*` through `lib/api.ts`; `components/report.tsx` draws the report (colours from the validated palette in `app/globals.css`). `e2e/smoke.mjs` is the Playwright smoke test (desktop and 375 px).
- `docs/hosting.md` (near-free hosting), `docs/roadmap.md` (phases and later items), `docs/known-issues.md`.
- `data/decks/` sample decks (Forge precons), `data/puzzles/` AI puzzles plus `baseline.json`.

## Setup
```bash
scripts/build-forge.sh                       # clones Forge at the pinned commit into .forge, applies patches, mvn install (~8 min)
(cd engine-bridge && MTGSIM_FORGE_ASSETS=$PWD/../.forge/forge-gui mvn -B package)   # builds target/engine-bridge.jar, runs JUnit
cd backend && python3.12 -m venv .venv && .venv/bin/pip install -e '.[dev]'
export MTGSIM_FORGE_ASSETS=$PWD/../.forge/forge-gui MTGSIM_BRIDGE_JAR=$PWD/../engine-bridge/target/engine-bridge.jar
docker compose up -d postgres redis mailpit  # card sync, API and workers
```

## Run
- Batch: `mtgsim run --decks a.txt b.txt c.txt d.txt --games 100 --rules standard [--seed N] [--workers N] [--set commander_damage=0]`. Writes `runs/run-<seed>/` (run.json, results.jsonl, games/*.jsonl.gz, report.json).
- Benchmark: `mtgsim benchmark [--games 200] [--mc | --mc-one-seat] [--compare data/benchmarks/<old>.json]` plays the fixed pod (four sample decks, fixed seed, standard rules) and writes blunders per 100 turns per deck and per Forge archetype plus seconds per game. Judge every AI change against the baselines in `data/benchmarks/`.
- Puzzles: `mtgsim puzzles --dir ../data/puzzles --baseline ../data/puzzles/baseline.json`.
- Cards: `MTGSIM_DATABASE_URL=postgresql+psycopg://mtgsim:mtgsim@localhost:5432/mtgsim mtgsim cards sync` (downloads Scryfall oracle cards, `--file` to use a local copy, then the unique-artwork file for renamed printings such as Secret Lair, `--aliases-file` / `--no-aliases`). Deck names are rewritten to oracle names on parse and save. Then `run` validates banned list and colour identity.
- Migrations: `cd backend && alembic upgrade head`.
- Web stack: `mtgsim api` (port 8000) and `mtgsim worker` (keeps `MTGSIM_BRIDGES` warm bridges; one RQ SimpleWorker, no fork per job), both reading `MTGSIM_DATABASE_URL`, `MTGSIM_REDIS_URL`, `MTGSIM_STORAGE_DIR`. Without `MTGSIM_SMTP_URL`, emails go to `MTGSIM_OUTBOX_DIR`. `mtgsim vapid` prints browser-push keys. Or `docker compose up -d` for everything.
- Web: `cd web && npm ci && MTGSIM_API_URL=http://127.0.0.1:8000 npm run dev` (port 3000). The rewrite target is fixed at build time, so production builds take `MTGSIM_API_URL` as a build arg.
- End-to-end: `python scripts/api_smoke.py --outbox <outbox dir> --games 10` against a running API and worker.

## Tests
- Python: `cd backend && ruff check . && ruff format --check . && mypy && pytest -q` (engine tests skip without the env vars; `pytest -m engine` runs them). API tests use in-memory SQLite and a fake engine pool (`tests/conftest.py`); CI also checks the migrations against Postgres (`alembic upgrade head && alembic check`).
- Web: `cd web && npm run lint && npm run typecheck && npx prettier --check "app/**/*.tsx" "components/**/*.tsx" "lib/**/*.ts" && npm run build`. Browser smoke test against a running stack: `node e2e/smoke.mjs --base http://127.0.0.1:3000 --outbox <outbox dir>`; it fails if any page scrolls sideways at 375 px.
- Java: `cd engine-bridge && MTGSIM_FORGE_ASSETS=... mvn -B package` (EngineTest plays real games; skipped without assets).
- After a failure, re-run only what failed while fixing it.

## Conventions
- Python: ruff (line length 110), mypy strict, pytest. Java: Maven, JUnit 5, Java 17. Web: ESLint, Prettier (print width 120), every page usable at 375 px with 44 px touch targets.
- Rounds, not Forge turns: `turn` in events and `win_round` count each player's turn once. The turn cap draws when the starting player's Nth turn begins.
- API: the web app proxies `/api/*` to the API, so the session cookie is first-party (httpOnly, SameSite=Lax). Every route that touches a user's data loads it through an `own_*` helper that 404s other users' rows. Raw game event logs include hands, so no route returns them; `/runs/{id}/games/{n}/log` (and the share version) returns only the public play log from `runs/playlog.py`, which whitelists what every player could see. `/games/{n}/replay` and `/games/{n}/live` add the board at each log line from `runs/replay.py` (hands as counts; `?hands=true` shows them to the run's owner only, never on share links). Live games are read from `games/NNNN.live.jsonl`, which the batch writes while a game plays and deletes when its `.jsonl.gz` is saved.
- New tables or columns need an Alembic migration (`alembic revision --autogenerate`), checked by `alembic check` in CI.
- Seat 0 always takes the first turn; the backend rotates `seat_order` (Williams design) to balance seats.
- Forge threads must be named `Game...`: Forge runs state changes inline only on threads with that prefix.
