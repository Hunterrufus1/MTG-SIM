# mtg-sim

Commander (EDH) simulator: submit 2 or 4 decklists, pick a rules variant and a run size, and get win-rate stats with confidence intervals. Built on the [Forge](https://github.com/Card-Forge/forge) rules engine.

Status: Phase 2, the first web version. Run everything with `docker compose up -d` and open http://localhost:3000 (emails land in Mailpit at http://localhost:8025). Hosting for almost nothing: [docs/hosting.md](docs/hosting.md).

The command line still works:

```bash
mtgsim run --decks data/decks/elves.txt data/decks/wizards.txt data/decks/dragons.txt data/decks/deathtoll.txt \
  --games 100 --rules standard --seed 2026
```

Setup, tests and conventions are in [CLAUDE.md](CLAUDE.md). Forge internals we rely on are in [docs/forge-notes.md](docs/forge-notes.md).

## Licence

GPL-3.0, the same as Forge. See [LICENSE](LICENSE).
