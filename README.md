# mtg-sim

Commander (EDH) simulator: add 2 or 4 decklists, pick a rules variant and a run size, and get win-rate stats with confidence intervals, replays and card impact. Built on the [Forge](https://github.com/Card-Forge/forge) rules engine. Everything runs on your own computer.

## Download and run

1. Download the file for your computer from the [latest release](https://github.com/hunterrufus1/mtg-sim/releases/latest):
   - Windows 10 or 11: `mtg-sim-<version>-windows-x64.zip`
   - Linux (x86-64): `mtg-sim-<version>-linux-x64.tar.gz`
2. Unzip it anywhere. Nothing else needs installing: Java and Python come inside.
3. Start it:
   - **Windows:** double-click **MTG Sim** in the `mtg-sim` folder. The first time, Windows may say it protected your PC, because the app isn't signed: click **More info**, then **Run anyway**.
   - **Linux:** run `./mtg-sim` in the folder, or run `./make-shortcut.sh` once to add MTG Sim to your applications menu. It opens in its own window if Chrome, Chromium or Edge is installed, otherwise in a browser tab.
4. The first launch downloads the card data from Scryfall (needs internet, a minute or two).

Closing the window stops the app. Runs that were playing pick up where they left off the next time you open it. Your decks and runs are saved in your user folder (`%LOCALAPPDATA%\mtg-sim` on Windows, `~/.local/share/mtg-sim` on Linux), so a new version keeps them: unzip the new one and delete the old folder.

How many games play at once is on the Settings page. Each one needs about 1.5 to 2 GB of memory; the app suggests a number for your computer.

## Command line

```bash
mtgsim run --decks data/decks/elves.txt data/decks/wizards.txt data/decks/dragons.txt data/decks/deathtoll.txt \
  --games 100 --rules standard --seed 2026
```

Building from source, tests and conventions are in [CLAUDE.md](CLAUDE.md). Forge internals we rely on are in [docs/forge-notes.md](docs/forge-notes.md).

## Licence

GPL-3.0, the same as Forge. See [LICENSE](LICENSE).
