# Roadmap

The build plan's phases, with items added since. One phase at a time; acceptance checks pass before the next.

| Phase | What | Status |
| --- | --- | --- |
| 0 | Forge spike | done |
| 1 | CLI proof of concept | done |
| 2 | First web version: accounts, decks, runs, reports, background runs, notifications (accounts and notifications removed in Phase 5) | done |
| 3 | Spectate and replays: text play log, board replay with scrubber, live spectating, owner-only hands toggle | done, pending acceptance |
| 4 | Deck-aware AI | in progress |
| 5 | Go live: a downloadable app for Windows and Linux, run on each user's own computer | in progress |
| 6 | Play mode, look-ahead, validation | |
| 7 | Later (below) | |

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
    - Combos (John, 2026-12-17; started): the deck page lists the deck's combos, 2 cards to start with and more added one at a time (up to 10, 2026-12-17). The AI puts a listed combo together once its other cards are in play or in hand and the mana pays for the rest (look-ahead on or off), tutors fetch the last missing card, the look-ahead scores an assembled combo, and its cards aren't discarded by choice (Forge patch 0033). Once a listed combo is on the table the AI goes round its loop while each round gains something, looking two steps ahead when one isn't enough (patch 0034, KI-F35, KI-42). The report shows how often each listed combo was assembled, in which round, and the win rate with and without it (KI-9). Next: marking a win as a combo win, instant-speed loops in an opponent's turn, suggestions from Commander Spellbook.
  - Mulligan rules, e.g. "keep only with 3–5 lands and one of these cards".
  - Free-text notes: shown on the deck page only; the AI can't use them.
  - Built so far (step 3): up to two **themes** per deck (tokens, +1/+1 counters, reanimator, storm, voltron, aristocrats, spellslinger, landfall, artifacts, tribal, stax, discard, lifegain, blink, donate; John asked for the more specific ones on 2026-11-24, blink on 2026-12-16, donate on 2027-01-01) and **card tags** (cast early (lands too since 2026-12-30), key card, keep, sacrifice first, blink this, don't blink, tutor for this since 2026-12-29, and give away and never give away since 2027-01-01), edited in "How the AI plays it" on the deck page. Run pages say which decks played with hints. Next: mulligan rules and win conditions.
  - Each hint the AI reads needs a test showing it changes play, and bumps `AI_VERSION`. Reports say which runs used hints, so stats with and without hints aren't mixed.
- **Threat scoring** (step 4). One public score per player each turn (board, hand size, life, combo pieces in play, commander damage dealt), used for removal, counterspells, board wipes and evasive attackers (the rest of an attack keeps Forge's choice of player, plus commander damage and lethal in reach); shown on the replay board. Hand-tuned weights; see `docs/forge-notes.md`. Benchmark: missed lethal down a third, games 13% faster, other blunders unchanged.
- **Step 5** (John, 2026-11-24, replacing mulligan rules, win conditions, deck notes and goldfish mulligans): crack-back awareness (built, off by default: no gain in the benchmark), look-ahead tested on one seat (it doesn't win more), and card impact on every report with Helps / Hurts / Unclear and a reliability badge.
- **Step 6** (John, 2026-11-25): smarter mulligans, spell-heavy decks, and no blunder for mana held up for interaction. Commander mulligans keep hands with lands and a plan (on); spell timing casts sorcery-speed spells first and keeps instants and counterspell mana for opponents' turns (built, off by default: no gain in the benchmark); the unused-mana check sets aside mana for the instants and flash cards in hand. Kept opening hands are logged (`opening_hands`, server-side only) and benchmarks report mulligans per game.
- **Step 7** (John, 2026-11-25): look-ahead that helps in a pod. Opponents' boards and hands count as their average, and tribal decks are no longer read as aggro (rule `ai_pod_lookahead`, on). The look-ahead seat now wins 28.5% against 23.5% (was 22% against 26%); with the rule off on the same day it was 27.5% against 24.2%, so most of the gain is the newer AI around it. Also: no daily limit on 1,000-game runs by default (`MTGSIM_DEEP_RUNS_PER_DAY`, 0 = none).
- **Even out archetypes** (John, 2026-12-16; plan in the "Evening out AI win rates across archetypes" doc). In a 1v1 round robin 214 of 220 wins were combat damage and storm, blink, wizards and reanimator decks finished last (KI-35, KI-36). Built so far: the archetype benchmark (`mtgsim benchmark --archetypes`; baseline `data/benchmarks/archetypes-forge-default-9.json`: dragons 74%, elves 67%, blink and reanimator 60%, deathtoll 48%, storm 36%, spellslinger 29%, wizards 26%, 6 games a pair) and "Cards the AI struggles with" on the deck page (cards Forge marks `AI:RemoveDeck:All`, and cards drawn in 10+ games of the deck's runs but cast in a quarter or fewer, instants left out). Commander storm turn (Forge patch 0017, `ai_storm_plan`, on by default; `archetypes-forge-default-10.json`: spellslinger 29% → 38%, storm 36% → 38%, spread stdev 0.168 → 0.148, within noise) and flagged creatures, artifacts and enchantments cast like other cards (patch 0018, `ai_flagged_permanents`; `archetypes-forge-default-11.json`: wizards 26% → 38%, spread 0.48 → 0.33). Sacrifice outlets finish a player (patch 0019, `ai_sacrifice_finish`; no benchmark game changed). Windfall and Past in Flames cast when they pay off (patch 0020, `ai_flagged_spells`; one benchmark game changed). Combat storm cards before the attack and card logic for Creative Technique and Surge to Victory (patches 0021, 0022, `ai_card_logic`; within noise). Next: non-combat wins (alternate wins, two-card combos), card logic for the cards held most, +1/+1 counters sub-themes.
- **Deep AI option** (John, 2026-11-24). Forge's Monte Carlo look-ahead had been off in every run. It's now a "Deep AI (look-ahead)" checkbox on the new-run page, off by default because games take longer. Runs with it get `+mc` on their `ai_version`, so they aren't mixed with plain runs. Benchmark numbers for both are in `data/benchmarks/`.

## Phase 5: go live as a downloadable app

John's choice (2026-12-13), replacing the hosted site with a local runner (2026-11-24): people download the
app from GitHub Releases and run everything on their own computer, in its own window (John asked for an
app window rather than a browser tab). Details: [docs/releases.md](releases.md).

- Removed: accounts and sign-in (magic links, Google), email and browser push, share links, the daily
  deep-run limit, Postgres, Redis and the RQ worker, Docker Compose, and the hosting plan (Oracle VM,
  DuckDNS, Caddy, Gmail SMTP). The runner pairing and "My computers" pages were never built.
- One built-in local user owns everything, so the API's ownership checks stay.
- SQLite in the user's data folder; runs play on a background thread in the app and resume after a restart.
- The web app is a static build served by the app (`mtgsim app`), on 127.0.0.1 only.
- New: Settings page (games at once, update card data, data folder, quit), first-launch card download,
  "new version" banner, a note and desktop notification when a run finishes.
- Updates itself from GitHub Releases (John, 2026-12-16): downloads a new version in the background and
  installs it when the app closes or on "Restart and update" (`docs/releases.md`).
- One-file downloads (John, 2026-12-13): a Windows installer (`.exe`, Inno Setup, Start menu and desktop
  shortcuts) and a Linux AppImage, built and tested by the "App downloads" workflow, unsigned (everything
  stays free). A Mac build would need pywebview's macOS packages and a test machine.
- Acceptance: on Windows and Linux, install or download, start, add decks, play a 100-game run, and close the app partway
  through a run to check it resumes.

## Phase 7: later

- **A deck's game plan in the owner's own words, followed by the AI** (John, 2026-11-24). Example: "get Tinybones out, empty opponents' hands, steal their cards, win by drain". Not now: a phase-based plan builder and fixed goal sentences were turned down, and turning text into AI settings needs a language model, which isn't free yet. Revisit now that the app runs on the user's computer (a small local model could do it). Until then, themes, card tags, mulligan rules, win conditions and notes cover it.
From the plan:
- Deck version A/B comparisons, pod history.
- ~~Desktop local runner~~: moved up to Phase 5, which became the downloadable app.
- Learned position model.
- More formats.

Added since:
- **Proxy deck button** (John, 2026-11-24). On a deck page, a "Proxy deck" button makes a printable sheet of every card in the deck (commanders included, one image per copy) at true card size, 63 × 88 mm, on normal printer paper. That's 9 cards per page (3 × 3) on both US Letter and A4, with thin cut marks and margins that fit common printers' unprintable edges. The user picks the paper size. Printing must be at 100% scale, not "fit to page", and the page says so.
  - Build it as a print-CSS page (`@page` size and `mm` units) or a server-rendered PDF. Card images come from the Scryfall data we already sync (`image_uris`, cached), and double-faced cards print both faces.
  - Check before building: Scryfall's image-use guidelines and Wizards' Fan Content Policy. Proxies for casual play are common, but the page should mark itself as not for sale and keep Scryfall's attribution.
