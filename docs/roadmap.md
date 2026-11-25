# Roadmap

The build plan's phases, with items added since. One phase at a time; acceptance checks pass before the next.

| Phase | What | Status |
| --- | --- | --- |
| 0 | Forge spike | done |
| 1 | CLI proof of concept | done |
| 2 | First web version: accounts, decks, runs, reports, background runs, notifications | done |
| 3 | Spectate and replays: text play log, board replay with scrubber, live spectating, owner-only hands toggle | done, pending acceptance |
| 4 | Deck-aware AI | in progress |
| 5 | Go live: free site, games on each user's own computer (local runner) | planned |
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
  - Mulligan rules, e.g. "keep only with 3–5 lands and one of these cards".
  - Free-text notes: shown on the deck page only; the AI can't use them.
  - Built so far (step 3): up to two **themes** per deck (tokens, +1/+1 counters, reanimator, storm, voltron, aristocrats, spellslinger, landfall, artifacts, tribal, stax, discard, lifegain; John asked for the more specific ones on 2026-11-24) and **card tags** (cast early, key card, keep, sacrifice first), edited in "How the AI plays it" on the deck page. Run pages say which decks played with hints. Next: mulligan rules and win conditions.
  - Each hint the AI reads needs a test showing it changes play, and bumps `AI_VERSION`. Reports say which runs used hints, so stats with and without hints aren't mixed.
- **Threat scoring** (step 4). One public score per player each turn (board, hand size, life, combo pieces in play, commander damage dealt), used for removal, counterspells, board wipes and evasive attackers (the rest of an attack keeps Forge's choice of player, plus commander damage and lethal in reach); shown on the replay board. Hand-tuned weights; see `docs/forge-notes.md`. Benchmark: missed lethal down a third, games 13% faster, other blunders unchanged.
- **Step 5** (John, 2026-11-24, replacing mulligan rules, win conditions, deck notes and goldfish mulligans): crack-back awareness (built, off by default: no gain in the benchmark), look-ahead tested on one seat (it doesn't win more), and card impact on every report with Helps / Hurts / Unclear and a reliability badge.
- **Step 6** (John, 2026-11-25): smarter mulligans, spell-heavy decks, and no blunder for mana held up for interaction. Commander mulligans keep hands with lands and a plan (on); spell timing casts sorcery-speed spells first and keeps instants and counterspell mana for opponents' turns (built, off by default: no gain in the benchmark); the unused-mana check sets aside mana for the instants and flash cards in hand. Kept opening hands are logged (`opening_hands`, server-side only) and benchmarks report mulligans per game.
- **Step 7** (John, 2026-11-25): look-ahead that helps in a pod. Opponents' boards and hands count as their average, and tribal decks are no longer read as aggro (rule `ai_pod_lookahead`, on). The look-ahead seat now wins 28.5% against 23.5% (was 22% against 26%); with the rule off on the same day it was 27.5% against 24.2%, so most of the gain is the newer AI around it. Also: no daily limit on 1,000-game runs by default (`MTGSIM_DEEP_RUNS_PER_DAY`, 0 = none).
- **Deep AI option** (John, 2026-11-24). Forge's Monte Carlo look-ahead had been off in every run. It's now a "Deep AI (look-ahead)" checkbox on the new-run page, off by default because games take longer. Runs with it get `+mc` on their `ai_version`, so they aren't mixed with plain runs. Benchmark numbers for both are in `data/benchmarks/`.

## Phase 5: go live with a local runner

John's choice (2026-11-24): the site is hosted for free and plays only small shared runs itself. Each user installs a small runner on their own computer, pairs it with their account once, and it plays that user's runs and uploads the results, so nobody waits in a shared queue. Plan: [Plan: free site with a local runner](https://claude.ai/artifact/9fvdEt4S37TUkfnCo5LQcz).

- Runner API on the site: pairing codes, per-runner tokens (stored hashed, revocable), claim, heartbeat, and upload of each game's result and log. The site works out stats from the uploaded logs.
- The runner: Java with a bundled runtime, reusing the engine bridge, one engine per core, resumes after a restart, streams live games. Command line and Docker first.
- Web: "My computers" page, "My computer" choice on run setup, "Waiting for your computer" on the run page.
- Installers for Windows (`.msi`), Mac (`.dmg`) and Linux (`.deb`, `.rpm`, `.tar.gz`) built by `jpackage` on GitHub Actions and published on GitHub Releases. Unsigned (John, 2026-11-24: everything stays free); the download page explains the one-time Windows and macOS warnings.
- Hosting: Oracle Cloud Always Free VM (`docs/hosting.md`). Address (John, 2026-11-25): a free DuckDNS subdomain for now, served by Caddy (automatic HTTPS) with ports 80 and 443 open, instead of a Cloudflare Tunnel. The site keeps one small engine, shared by all users in one queue, for "Watch 1 game" and runs of up to 10 four-player games (John, 2026-11-24). Bigger runs need the runner. Before go-live: rate limits on sign-in emails and on the shared engine (KI-24, KI-25).
- Acceptance: pair and play a 100-game run on Windows, Mac and Linux (John has no Mac, so the Mac runner is tested by GitHub Actions on macOS); results match a run made the current way with the same seed; a run resumes after the runner is closed mid-run.

## Phase 7: later

- **A deck's game plan in the owner's own words, followed by the AI** (John, 2026-11-24). Example: "get Tinybones out, empty opponents' hands, steal their cards, win by drain". Not now: a phase-based plan builder and fixed goal sentences were turned down, and turning text into AI settings needs a language model, which isn't free yet. Revisit once the local runner exists (a small model on the user's computer could do it). Until then, themes, card tags, mulligan rules, win conditions and notes cover it.
From the plan:
- Deck version A/B comparisons, pod history.
- ~~Desktop local runner~~: moved up to Phase 5.
- Learned position model.
- More formats.

Added since:
- **Proxy deck button** (John, 2026-11-24). On a deck page, a "Proxy deck" button makes a printable sheet of every card in the deck (commanders included, one image per copy) at true card size, 63 × 88 mm, on normal printer paper. That's 9 cards per page (3 × 3) on both US Letter and A4, with thin cut marks and margins that fit common printers' unprintable edges. The user picks the paper size. Printing must be at 100% scale, not "fit to page", and the page says so.
  - Build it as a print-CSS page (`@page` size and `mm` units) or a server-rendered PDF. Card images come from the Scryfall data we already sync (`image_uris`, cached), and double-faced cards print both faces.
  - Check before building: Scryfall's image-use guidelines and Wizards' Fan Content Policy. Proxies for casual play are common, but the page should mark itself as not for sale and keep Scryfall's attribution.
