# Roadmap

The build plan's phases, with items added since. One phase at a time; acceptance checks pass before the next.

| Phase | What | Status |
| --- | --- | --- |
| 0 | Forge spike | done |
| 1 | CLI proof of concept | done |
| 2 | First web version: accounts, decks, runs, reports, background runs, notifications | done |
| 3 | Spectate and replays: text play log, board replay with scrubber, live spectating, owner-only hands toggle | done, pending acceptance |
| 4 | Deck-aware AI | |
| 5 | Play mode, look-ahead, validation | |
| 6 | Later (below) | |

## Phase 3: notes

- Live spectating polls `GET /runs/{id}/games/{n}/live?since=N` once a second instead of the plan's WebSocket: Next.js rewrites (how the web app reaches the API) don't carry WebSocket upgrades, and polling needs nothing new on the free hosting. The worker streams each game's events to `games/NNNN.live.jsonl` while it plays.
- A "Watch 1 game" run (mode `spectate`) waits in the same queue as batch runs.
- The hands toggle is for the run's owner only (all four seats are the owner's AI games); share links never get hands.

## Phase 4: deck-aware AI

From the plan: archetype detection with override, Commander Spellbook combo awareness, threat scoring, goldfish-based mulligans, card impact stats, puzzle suite to 30.

Added since:
- **Deck hints** (John, 2026-11-24). Users tell the AI how their deck should be played. Built in Phase 4 together with the AI that uses it (John chose not to ship the input screen early). Saved in the existing `decks.hints` JSON column.
  - Card tags: protect, tutor target, combo piece, hold until it wins, cast early, don't counter or remove. Where Forge already has a per-card AI setting (card script SVars), the bridge sets it; the rest need new AI code.
  - Game plan: win conditions, key combos picked from the deck's cards (suggested from Commander Spellbook), archetype override.
  - Mulligan rules, e.g. "keep only with 3–5 lands and one of these cards".
  - Free-text notes: shown on the deck page only; the AI can't use them.
  - Each hint the AI reads needs a test showing it changes play, and bumps `AI_VERSION`. Reports say which runs used hints, so stats with and without hints aren't mixed.
- **Deep AI option** (John, 2026-11-24). Forge's Monte Carlo look-ahead had been off in every run. It's now a "Deep AI (look-ahead)" checkbox on the new-run page, off by default because games take longer. Runs with it get `+mc` on their `ai_version`, so they aren't mixed with plain runs. Benchmark numbers for both are in `data/benchmarks/`.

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
