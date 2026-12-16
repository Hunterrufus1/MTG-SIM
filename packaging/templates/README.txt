mtg-sim {version}
=================

Start it
  Windows: from the Start menu or desktop shortcut "MTG Sim". (In this folder, "MTG Sim.cmd" does the same.)
  Linux:   double-click the AppImage, or in this folder run ./mtg-sim.
           It opens in its own window if Chrome, Chromium or Edge is installed, otherwise in a browser tab.

The first launch downloads the card data from Scryfall (needs internet, a minute or two).

Closing the window stops the app. Runs that were playing pick up where they left off next time.

Your decks and runs are saved in your user folder (the Settings page shows where), not in this folder.
The app updates itself: when a new version is out it downloads it and installs it when you close the app
(or click "Restart and update"). Turn this off on the Settings page. Your decks and runs carry over.

If it doesn't start
  Look at logs/app.log in the data folder:
    Windows: %LOCALAPPDATA%\mtg-sim\logs\app.log
    Linux:   ~/.local/share/mtg-sim/logs/app.log
  or start it with "MTG Sim (with log window).cmd" on Windows, or ./mtg-sim in a terminal on Linux.

mtg-sim is free software under the GPL-3.0 (see LICENSE). It uses the Forge engine (GPL-3.0), card data
from Scryfall, and a Java runtime from Eclipse Temurin.
Source: https://github.com/hunterrufus1/mtg-sim
