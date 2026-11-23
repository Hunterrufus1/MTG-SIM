# CLAUDE.md

Commander simulator wrapping Forge. Build plan phases: 0 Forge spike (done), 1 CLI proof of concept, 2 web, 3 spectate/replay, 4 deck-aware AI, 5 play mode.

## Working rules
- One phase at a time; acceptance checks pass before the next phase.
- Where the plan disagrees with Forge's code, trust the code and record it in `docs/forge-notes.md`.
- Never send hidden information to a client. Filter game state on the server.
- Ask before adding a paid service or changing the licence.
- Tests alongside code. Every stat and every AI change needs a test.

## Conventions
- Python: ruff, mypy, pytest. Java: Maven, JUnit (Java 17). Web: ESLint, Prettier.

## Forge (Phase 0 spike)
- Forge pinned at `Card-Forge/forge@e8a73c8f`. Build: `mvn -B -DskipTests -Dcheckstyle.skip -pl forge-gui-desktop -am install`.
- Headless sim: run from Forge's `forge-gui/` dir, see `docs/forge-notes.md`. Always pass `-c` (timeout counts as draw).
- `scripts/phase0-timing.sh` reproduces the Phase 0 timings (paths are sandbox paths; edit before use).

## Services
None yet (Phase 1 adds docker-compose with Postgres and Redis).
