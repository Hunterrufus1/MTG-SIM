mtg-sim {version}
=================

Start it
  Windows: double-click "MTG Sim" (MTG Sim.cmd). The first time, Windows may say it protected your PC:
           click "More info", then "Run anyway".
  Linux:   run ./mtg-sim, or run ./make-shortcut.sh once to add MTG Sim to your applications menu.
           It opens in its own window if Chrome, Chromium or Edge is installed, otherwise in a browser tab.

The first launch downloads the card data from Scryfall (needs internet, a minute or two).

Closing the window stops the app. Runs that were playing pick up where they left off next time.

Your decks and runs are saved in your user folder (the Settings page shows where), not in this folder.
To update, download the new version, unzip it, and delete this folder; your decks and runs carry over.

If it doesn't start
  Look at logs/app.log in the data folder:
    Windows: %LOCALAPPDATA%\mtg-sim\logs\app.log
    Linux:   ~/.local/share/mtg-sim/logs/app.log
  or start it with "MTG Sim (with log window).cmd" on Windows, or ./mtg-sim in a terminal on Linux.

mtg-sim is free software under the GPL-3.0 (see LICENSE). It uses the Forge engine (GPL-3.0), card data
from Scryfall, and a Java runtime from Eclipse Temurin.
Source: https://github.com/hunterrufus1/mtg-sim
