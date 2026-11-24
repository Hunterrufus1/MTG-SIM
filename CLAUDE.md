# CLAUDE.md

Commander simulator wrapping Forge. Build plan phases: 0 Forge spike (done), 1 CLI proof of concept (this), 2 web, 3 spectate/replay, 4 deck-aware AI, 5 play mode.

## Working rules
- One phase at a time; acceptance checks pass before the next phase.
- Where the plan disagrees with Forge's code, trust the code and record it in `docs/forge-notes.md`.
- Never send hidden information to a client. Filter game state on the server. (Event logs and board snapshots include hands; they are server-side only.)
- Log every bug, bad AI play or sim gap you find in `docs/known-issues.md` when you find it, and move it to Fixed (with the commit or PR) when it's resolved.
- Ask before adding a paid service or changing the licence (GPL-3.0).
- Tests alongside code. Every stat and every AI change needs a test. Every AI change bumps `AI_VERSION` in `backend/app/runs/batch.py`.

## Layout
- `forge/FORGE_COMMIT`, `forge/patches/`: pinned Forge plus our patch (commander damage threshold, free first mulligan, fixed starting player).
- `engine-bridge/`: Java 17 / Maven. `BridgeMain` (JSON lines on stdin/stdout), `GameRunner`, `PuzzleRunner`, `EventLogger`, `RulesConfig`, `RoundCounter`.
- `backend/app/`: Python 3.12. `decks/` parser and validation, `cards/` Scryfall sync, `engine/` bridge client and pool, `runs/` rules presets, seat rotation and batches, `stats/` report and blunder detector, `puzzles/` harness, `cli.py`.
- `data/decks/` sample decks (Forge precons), `data/puzzles/` AI puzzles plus `baseline.json`.

## Setup
```bash
scripts/build-forge.sh                       # clones Forge at the pinned commit into .forge, applies patches, mvn install (~8 min)
(cd engine-bridge && MTGSIM_FORGE_ASSETS=$PWD/../.forge/forge-gui mvn -B package)   # builds target/engine-bridge.jar, runs JUnit
cd backend && python3.12 -m venv .venv && .venv/bin/pip install -e '.[dev]'
export MTGSIM_FORGE_ASSETS=$PWD/../.forge/forge-gui MTGSIM_BRIDGE_JAR=$PWD/../engine-bridge/target/engine-bridge.jar
docker compose up -d postgres                # only needed for card sync
```

## Run
- Batch: `mtgsim run --decks a.txt b.txt c.txt d.txt --games 100 --rules standard [--seed N] [--workers N] [--set commander_damage=0]`. Writes `runs/run-<seed>/` (run.json, results.jsonl, games/*.jsonl.gz, report.json).
- Puzzles: `mtgsim puzzles --dir ../data/puzzles --baseline ../data/puzzles/baseline.json`.
- Cards: `MTGSIM_DATABASE_URL=postgresql+psycopg://mtgsim:mtgsim@localhost:5432/mtgsim mtgsim cards sync` (downloads Scryfall oracle cards; `--file` to use a local copy). Then `run` validates banned list and colour identity.
- Migrations: `cd backend && alembic upgrade head`.

## Tests
- Python: `cd backend && ruff check . && ruff format --check . && mypy && pytest -q` (engine tests skip without the env vars; `pytest -m engine` runs them).
- Java: `cd engine-bridge && MTGSIM_FORGE_ASSETS=... mvn -B package` (EngineTest plays real games; skipped without assets).
- After a failure, re-run only what failed while fixing it.

## Conventions
- Python: ruff (line length 110), mypy strict, pytest. Java: Maven, JUnit 5, Java 17. Web: ESLint, Prettier (from Phase 2).
- Rounds, not Forge turns: `turn` in events and `win_round` count each player's turn once. The turn cap draws when the starting player's Nth turn begins.
- Seat 0 always takes the first turn; the backend rotates `seat_order` (Williams design) to balance seats.
- Forge threads must be named `Game...`: Forge runs state changes inline only on threads with that prefix.
