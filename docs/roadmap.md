# Roadmap

The build plan's phases, with items added since. One phase at a time; acceptance checks pass before the next.

| Phase | What | Status |
| --- | --- | --- |
| 0 | Forge spike | done |
| 1 | CLI proof of concept | done |
| 2 | First web version: accounts, decks, runs, reports, background runs, notifications | done |
| 3 | Spectate and replays | started: public text play log per game |
| 4 | Deck-aware AI | |
| 5 | Play mode, look-ahead, validation | |
| 6 | Later (below) | |

## Phase 6: later

From the plan:
- Deck version A/B comparisons, pod history.
- Desktop local runner for unlimited runs on the user's machine. This also adds free capacity to the site's queue (see the hosting notes).
- Learned position model.
- More formats.

Added since:
- **Proxy deck button** (John, 2026-11-24). On a deck page, a "Proxy deck" button makes a printable sheet of every card in the deck (commanders included, one image per copy) at true card size, 63 × 88 mm, on normal printer paper. That's 9 cards per page (3 × 3) on both US Letter and A4, with thin cut marks and margins that fit common printers' unprintable edges. The user picks the paper size. Printing must be at 100% scale, not "fit to page", and the page says so.
  - Build it as a print-CSS page (`@page` size and `mm` units) or a server-rendered PDF. Card images come from the Scryfall data we already sync (`image_uris`, cached), and double-faced cards print both faces.
  - Check before building: Scryfall's image-use guidelines and Wizards' Fan Content Policy. Proxies for casual play are common, but the page should mark itself as not for sale and keep Scryfall's attribution.
