# mtg-sim

Commander (EDH) simulator: add 2 or 4 decklists, pick a rules variant and a number of games or a time limit, and get win-rate stats with confidence intervals, replays and card impact. Built on the [Forge](https://github.com/Card-Forge/forge) rules engine. Everything runs on your own computer.

## Download and run

Download one file for your computer from the [latest release](https://github.com/hunterrufus1/mtg-sim/releases/latest). Nothing else needs installing: Java and Python come inside.

- **Windows 10 or 11:** `MTG-Sim-Setup-<version>.exe`. Run it. Windows may say it protected your PC, because the installer isn't signed: click **More info**, then **Run anyway**. It installs for your user only (no administrator password) and adds MTG Sim to the Start menu, plus the desktop if you tick the box. Uninstall it from Settings → Apps.
- **Linux (x86-64):** `MTG-Sim-<version>-x86_64.AppImage`. Make it executable (right-click → Properties → "Allow executing as program", or `chmod +x MTG-Sim-*.AppImage`) and double-click it. It opens in its own window if Chrome, Chromium or Edge is installed, otherwise in a browser tab.

The first launch downloads the card data from Scryfall (needs internet, a minute or two).

Closing the window stops the app. Runs that were playing pick up where they left off the next time you open it. Your decks and runs are saved in your user folder (`%LOCALAPPDATA%\mtg-sim` on Windows, `~/.local/share/mtg-sim` on Linux), so they carry over to new versions. The app updates itself: when a new version is out, it downloads it in the background and installs it when you close the app, or straight away with **Restart and update**. You can turn this off on the Settings page.

How many games play at once is on the Settings page. Each one needs about 1.5 to 2 GB of memory; the app suggests a number for your computer.


## Licence

GPL-3.0, the same as Forge. See [LICENSE](LICENSE).
