# Known issues

A running list of the bugs, bad AI plays and gaps we find while building the simulator. Add an entry as
soon as something turns up, and move it to **Fixed** with the commit or PR when it's resolved. Forge
behaviour that is by design (not a bug) goes in `docs/forge-notes.md` instead. That file can link here.

Each entry has an id, an area, the date and phase it was found in, and its status. The areas are
Scryfall, Forge AI, Forge engine, Sim (bridge and backend), Stats, and Build/CI.

## Open

### KI-1 · Forge AI · misses lethal in 4-player puzzles
Found 2026-11-23, Phase 1. `lethal-04-pick-the-open-player`: only seat 2 is low and has no blockers,
and the AI doesn't send its whole team at them. It's listed as a known failure in
`data/puzzles/baseline.json`. To fix in Phase 4 (deck-aware AI).

### KI-2 · Forge AI · taps out instead of holding up a counter
Found 2026-11-23, Phase 1. `hold-up-02-dont-tap-out`: the AI is on 5 life against an open red player
with cards in hand. It casts the Ogre and taps below Counterspell, then dies to Lava Axe. It's a
known failure in the baseline. To fix in Phase 4.
Update 2026-11-25: with spell timing (Forge patch 0008) the AI now keeps the Ogre in hand, but it still
dies. Its Counterspell is refused with `CantPlaySa` (`Spell.canPlayFromHost` returns null) once the AI's
own turn has passed, even with no Ogre in hand; with the opponent's turn first (hold-up-01) it counters.
The cause is in Forge's casting checks, not in tapping out.

### KI-3 · Forge AI · doesn't bounce a lethal flier on the opponent's turn
Found 2026-11-23, Phase 1. `must-answer-03-bounce-the-flier`: Serra Angel hits for exactly lethal, our
Bears can't block it, and the AI holds Unsummon instead of using it. It's a known failure in the
baseline. To fix in Phase 4.

### KI-4 · Forge AI · heuristic blunder rate is high and differs by deck
Found 2026-11-24, Phase 1 (100 four-player games). The heuristic blunder rates per 100 turns were:

| Deck | Blunders per 100 turns |
|---|---|
| elves | 21.4 |
| wizards | 27.8 |
| dragons | 12.7 |
| deathtoll | 26.9 |

The breakdown by type:

| Blunder type | Per 100 turns, by deck |
|---|---|
| unused mana | 9.0 to 19.4 |
| bad attack | 1.5 to 11.9 |
| missed lethal | 0.2 to 0.6 |

The detector is a heuristic, so some of these aren't real mistakes. A deck the AI plays badly will
look weaker than it is. This is a baseline for Phase 4. Next step: sample flagged turns by hand to
measure the detector's false-positive rate.

### KI-5 · Forge AI · wall-clock deadlines in AI decisions
Found 2026-11-23, Phase 0. `AiController` and `AvailableActions` use `System.nanoTime()` deadlines
for some decisions, and `Game.AI_TIMEOUT` defaults to 5 s. On a loaded machine, a decision can time
out differently, so the same seed can play a different game. **Mitigated:** the bridge sets
`AI_TIMEOUT` to 60 s (30 s since 2026-12-29, KI-17), and 20 of 20 seeded replays matched. It isn't eliminated, though. A very slow
host, or many workers per core, could still diverge. A full fix would patch those deadlines to count
actions instead of time.

### KI-6 · Scryfall · sync never run against the live API
Found 2026-11-23, Phase 1. The build sandbox can't reach `api.scryfall.com`, so `mtgsim cards sync`
has only been tested with fixture files. The Scryfall bulk-data format, Duel Commander legality
(Scryfall `duel`), and names that differ between Forge and Scryfall (split, adventure and MDFC cards,
accents) are unchecked against real data. To do: run a real sync, then validate the four sample decks.

2026-11-24: the first live sync (`docker compose run --rm api mtgsim cards sync`) failed with
`KeyError: 'download_uri'`: the bulk-data list entry we got had no download link, though Scryfall's
docs still list that field. The sync now asks for the oracle-cards object directly, falls back to the
list and then to the entry's own `uri`, and stops with a clear message (and the `--file` workaround)
instead of a traceback. The next live run showed why: Scryfall now serves oracle cards as JSON Lines,
and its bulk object has only `jsonl_download_uri` (plus `compressed_size`). The sync now follows that
link and reads JSON arrays and JSON Lines, gzipped or not, both downloaded and from `--file`. Still to
do: confirm a live sync works, then the checks above.

### KI-7 · Stats · card win rate is biased by game length
Found 2026-11-23, Phase 1. Longer games draw more cards, so in decks that win long games every card
looks a little better. In decks that win fast, every card looks a little worse. The `delta` column
(drawn minus not drawn) removes the deck's overall rate but not all of the length effect. It's
documented in `docs/stats-spec.md`. A possible fix is to compare per draw or to stratify by game
length.

### KI-8 · Stats · "who eliminated whom" is approximate
Found 2026-11-23, Phase 1. The stat credits the controller of the last damage source to hit the
player. Life loss without damage (drain), poison and alternate wins aren't attributed yet.

### KI-9 · Stats · combo wins are not identified
Found 2026-11-23, Phase 1. Forge's `LifeReachedZero` covers both combat and drain, so wins are only
split into combat and noncombat (from the last life loss). Combo detection waits for Commander
Spellbook in Phase 4.
Update 2026-12-17 (PR 52): the report has a Combos section for the combos a deck lists in its hints: how often the
whole combo was on the battlefield or cast, the first round, and the deck's win rate with and without it (the
bridge logs `combo_assembled`). Still open: a win isn't marked as won by the combo, and combos a deck doesn't list
aren't found.

### KI-10 · Forge AI · commander plan still assumes 21 commander damage
Found 2026-11-23, Phase 1. Our patch makes the loss threshold configurable, and the AI's lethal check
uses it. Forge's `CommanderPlan` still weights commander damage against 21. That's harmless at the
default, but with a custom threshold the AI under- or over-values commander attacks.

### KI-11 · Sim · stopped games count as draws
Found 2026-11-23, Phase 1. A game ended by the turn cap, `max_seconds` (600 s), the event limit or a
bridge error counts as a draw. The `end_reason` field in the report tells these apart, but a slow host
could turn real games into timeout "draws". In the first 100-game run all 100 games ended in a win.

### KI-12 · Sim · Moxfield and Archidekt import never run against the live sites
Found 2026-11-24, Phase 2. The build sandbox can't reach either site, so the importers are tested only
with fixture JSON shaped like their current responses. Both endpoints are unofficial, and Moxfield
often blocks server requests. Pasting the list always works as a fallback. To do: try real links once
the site is hosted.

### KI-14 · Stats · partial reports rebuild from every saved game
Found 2026-11-24, Phase 2. While a run is going, each request to the progress page rebuilds the
report from all games so far. That's fine at 1,000 games, but it should be cached if many people
watch runs at once.
Update 2026-12-30: runs can now be any size up to 100,000 games. A 1v1 report takes about 0.1 s and 80 MB
at 1,000 games and 0.5 s and 145 MB at 5,000, and both grow with the number of games, so 100,000 would take
about 10 s and 2 GB. The run page now asks for a new report only every 2% more games once a run is past
2,000. To do: add games to a running total instead of rebuilding.

### KI-16 · Sim · engine stops while starting under Docker Desktop on Windows
Found 2026-11-24, Phase 2. John's first local run (Docker Desktop on Windows) failed about 5 s after
the worker started its engine bridges, while they were loading cards, with only
`bridge exited (code None)`. Docker had 16.6 GB, so it wasn't memory, and the bridge log stopped right
after Forge loaded its cards. The run's rules (1v1, life 40, commander damage off, turn cap 25) weren't
the cause: the bridges died before any game started, and those rules play fine here. The next run
started cleanly, and two bridges starting at once in a fresh runtime container never failed in three
tries here, so it looks like a one-off failure on first start. The error now includes the exit code,
a hint for out-of-memory and Java start-up failures, and the bridge's last stderr lines, and the pool
retries a bridge that dies while starting. Reopen with the new error text if it happens again.

### KI-17 · Sim · a run stalls when one game hangs
Found 2026-11-24, Phase 2. John's local runs stopped moving at 31/100 and then 68/100. Two causes are
known. First, until PR #13 progress only counted games in index order, so one slow game froze the
count while the other bridges kept playing; in the 875-game 4-player run here the median game took
34 s and the slowest 252 s, so a frozen count of a few minutes is normal on old code. Second, the
Python client read the bridge with no time limit. The bridge stops a game itself at `max_seconds`
(600 s, plus a 30 s guard), but a JVM that hangs outright (heap full and stuck in garbage collection,
or a Forge deadlock) never answers, and the run waited forever. The client now kills a bridge that
hasn't finished its game within `max_seconds` + 90 s, records that game as failed with the reason, and
starts a fresh JVM for the next game. Still unknown: which decks or cards make a game hang. Reopen with
the run's decks and `bridge-logs/` if a game fails with "did not finish within".

Update 2026-11-24: in John's 855-game check, 3 games were stopped at the 600 s limit (rounds 10, 11
and 19), costing about 10 minutes each. Here the slowest of 240 4-player games took 333 s in all, so
one turn running for minutes means the AI is stuck. The bridge now also stops a game when one turn has
run for `max_turn_seconds` (default 180, 0 turns it off), with the error "round R made no progress for
N s (stuck turn)", and prints the game thread's stack to the bridge log so the stuck spot can be found.

Update 2026-12-16: John's Windows logs from 2026-12-13 (14 engines at once) had 14 games stopped as stuck
turns. None was a loop: every stack was the AI or the rules engine grinding through a big board (blocks
predicted against dozens of tokens, counters doubled across a board, tokens made in bulk; see KI-34). The
limits counted wall-clock time, so with many engines sharing the cores, slow turns crossed 180 s. Both
limits now count the engine's CPU time (`CpuClock`), with the wall clock as a backstop at three times the
limit, and the client's watchdog and the stale-run check wait correspondingly longer. Patch 0014 also cuts
the slowest block search (KI-34). Reopen with the run's decks if "s of CPU time (stuck turn)" draws persist.

Update 2026-12-29: the per-turn limit is replaced (John's request). A game now times out when 45 s of CPU time
pass without any game action (`max_action_seconds`, error "no game action for 45 s of CPU time in round R"), so a
long turn that keeps moving is no longer cut off. The 600 s limit on a whole game is unchanged. See forge-notes.
The other side of it: an optional loop that keeps taking actions (KI-47) used to stop at 180 s and now runs until
Forge spots it, 200,000 events or 600 s. In 24 test games one such turn (Glorious Protector and Felidar Guardian
going round, seed 1, game 11) ran 354 s of CPU time and then ran out of memory (KI-32).

### KI-18 · Replay · what the board view can't show yet
Found 2026-11-24, Phase 3. The replay board is rebuilt from the event log, which doesn't record
everything: (1) a card shows its latest name for the whole game, so a clone (Body Double) shows as the
creature it copied from the moment it's cast (76 of 26,692 casts in 300 test games); (2) only
creatures' tapped state is known, from the combat and end-step snapshots, so lands never show as tapped.
Fixing these needs the bridge to log copies and tapping. (Stolen cards showing on their owner's side was
item 2 here; fixed as KI-F14. Toughness being the printed one was item 3; fixed as KI-F16.)

### KI-19 · Sim · run page shows "Unexpected token 'I', "Internal S"... is not valid JSON"
Found 2026-11-24, Phase 3. During a 100-game run (Tap vs Discard, standard rules, 34 games in) a poll of
the run page got a plain-text 500 "Internal Server Error". The web client parsed every reply as JSON, so
it showed the parse error, and the run page never cleared it. The client side is fixed on branch
PR 17 (readable message, the next good poll clears it, and the API answers unhandled errors with JSON,
naming the failing path). The server-side cause is unknown: no API logs were kept. If it happens again,
the message names the endpoint; get the traceback with `docker compose logs api`.

### KI-20 · Stats · the unused-mana blunder probably over-counts
Found 2026-11-24, Phase 4 benchmark. `unused_mana` is 13.9 per 100 turns with look-ahead off and still
13.4 with it on, two thirds of all blunders. The check counts untapped lands against a spell's mana
value and ignores colours, mana from creatures and rocks, and spells held for a reason (a counter, a
combo piece). Make it colour-aware and count other mana sources before using it to judge AI changes.
Update 2026-11-25 (John): mana held up for interaction no longer counts. The check sets aside the cost
of the dearest instant or flash card the player could cast. Re-scored on the same 200 games
(`data/benchmarks/forge-default-4-rescored.json`): unused mana 14.5 → 11.8 per 100 turns, wizards
15.7 → 8.5. Colours and other mana sources are still ignored.

### KI-21 · Forge AI · look-ahead is slow and barely changes the blunder count
Found 2026-11-24, Phase 4 benchmark (200 games each, same seed). With Forge's look-ahead on, blunders
went from 20.2 to 19.4 per 100 turns while games took 2.3 times as long (41 s to 97 s on average, the
longest 352 s). Win rates in an all-look-ahead pod can't show whether it plays better; that needs a
mixed pod (look-ahead on some seats only), which the bridge can't do yet because the setting is per
game. It stays a user option ("Deep AI"), off by default. Measured with look-ahead on one seat (2026-11-25, 200 games): that deck won 22% of games against 25.8% without it, so it doesn't win more either.

Update 2026-11-25: with the pod look-ahead (opponents averaged, Forge patch 0009) the look-ahead seat won 28.5% against 23.5% without it in the same one-seat test, and games were faster (40 s against 51 s). A control run with the rule off on the same day gave 27.5% against 24.2%, so on today's AI look-ahead already helps a little, and the patch adds about a point. The ranges still overlap.
### KI-22 · Forge engine · games crash with a NullPointerException
Found 2026-11-24, Phase 3. 16 of John's 855 games ended in an error after 2 to 72 s, all
`NullPointerException`, three of them `Cannot invoke "forge.game.card.Card.getController()" because
"card" is null`. The run page's error column was empty for them, because only bridge failures filled
it. Now a crashed game records the exception and the six innermost Forge frames
(`... at game.GameAction.changeZone:123 < ...`), the full trace goes to the bridge log, and the error
column shows the message for every failed game. A 240-game 4-player run of the sample precons here
had no crashes, so the cause is likely a card in John's decks. Next: get the new error text from a run
with those decks and patch Forge where it happens.

### KI-23 · Tests · `test_hands_are_counts_unless_asked` failed once
Found 2026-11-24, Phase 4 step 3. One full `pytest` run failed `tests/test_replay.py::test_hands_are_counts_unless_asked`;
six reruns of the test and two more full runs passed. Probably order or timing dependent. Watch CI for it.

### KI-26 · Forge AI · Mirror of the Forebears is never cast
Found 2026-11-25, Phase 4 benchmark. It's the card most often left in hand by the unused-mana check, in
both the wizards and dragons decks (163 end steps in 200 games). Forge's AI never casts it, probably
because its only ability copies a creature until end of turn and the AI sees no use for that.

### KI-27 · Forge AI · tribal Commander decks are read as aggro
Found 2026-11-25, Phase 4. `CommanderPlan.archetypeHint` makes every tribal or voltron commander deck
AGGRO, so the wizards and dragons decks were mulliganed by 60-card aggro rules (three plays of mana
value 3 or less by turn three): dragons went to five cards in 10% of games and threw back hands with
three lands and a mana rock. The mulligan now has its own Commander rule (Forge patch 0007), but the
archetype itself is unchanged and still steers Forge's look-ahead when that is on.
Update 2026-11-25: with the pod look-ahead rule (Forge patch 0009, on by default) tribal no longer means
aggro; voltron still does.

### KI-28 · App · the Windows window and launcher haven't been tried by a person yet
Found 2026-12-13, download version. CI builds the Windows app, starts it and plays 10 games through
it, but nobody has installed and started it on a desktop yet: the installer, the WebView2 window, the hidden console
(`pythonw.exe`), Windows' SmartScreen prompt and the engines stopping when the window closes (a job
object in `app/launcher.py`) are only checked on a real Windows desktop. Try them before announcing
the first release.

### KI-29 · App · on Linux without Chrome, Chromium or Edge it runs in a browser tab
Found 2026-12-13, download version. The app window on Linux is an app-mode Chromium window. Without one
installed the app opens a browser tab instead, and closing the tab doesn't stop the app: use Quit on
the Settings page or Ctrl+C in the terminal. A built-in window would need WebKitGTK or Qt in the
download (about 200 MB more), so it was left out.

### KI-30 · App · the Windows taskbar shows Python's icon
Found 2026-12-13, Windows installer. The shortcuts use the MTG Sim icon, but the running window comes from
`pythonw.exe`, so the taskbar shows Python's icon. Fixing it needs our own small launcher `.exe` with the
icon built in, or setting the window icon through pywebview's WinForms form.


### KI-31 · Forge AI · a charm copied by a mana ritual can recurse until the stack overflows
Found 2026-12-13 in John's Windows logs: 38 games failed with `StackOverflowError` in Forge's AI, looping
through `CharmAi.checkApiLogic`, `CopySpellAbilityAi` and `ManaAi.doManaRitualLogic` (Jeska's Will was on
the stack). Forge's own AI bug. Only that game fails, and the run carries on.

### KI-32 · Forge engine · token-heavy games can run out of the 3 GB heap
Found 2026-12-13 in John's Windows logs: two games crashed with `OutOfMemoryError: Java heap space` while
making tokens (`TokenEffectBase.makeTokenTable`). Only that game fails. Raise `MTGSIM_JAVA_OPTS`
(`-Xmx4g`) if it happens often.

### KI-33 · Stats · two-faced cards show by their front face in card stats
Found 2026-12-13. Forge reports a transforming or modal double-faced card by its front face
("Liliana, Heretical Healer"), so card stats list it under that name, not the deck's
"Front // Back". Commanders are still left out of card stats by either name.

Update 2027-01-02: most of this was a leak, now fixed (KI-F50), and a game that runs out of memory on an engine that
has played others is played again on a fresh one. Reopen if games still end with this error.

### KI-34 · Forge engine · big token boards make every check slow
Found 2026-12-16 while profiling. Most rules and AI checks visit every card in play or in the game:
`checkStaticAbilities` re-applies every continuous effect after each action, and a replacement check asks
all ~400 cards in a 4-player game for their replacement effects. With dozens of tokens the AI's combat
prediction multiplies that by attackers × blockers, so one turn can take minutes. Patch 0014 (
tap/untap checks limited to the battlefield and command zone, the triple-block search worked out once per blocker) made the
benchmark about 11% faster with identical games. Still open: an index of which cards have replacement effects
or static abilities, so those checks skip the rest, and a cap on block prediction for very wide boards.

Update 2026-12-16: patch 0015 batches runs of identical triggers (8 or more; 4 or more since John asked, 2026-12-16) (Scute Swarm, KI-34's worst case:
128 copies went from 84 s to 6 s) and caches the AI's land checks; the bridge uses Java's parallel garbage
collector. Patch 0016 skips other players' cards that can't offer the AI anything when it lists what it could
play (8% less CPU, identical games). Still open: the same fast pass for the player's own cards that can't be
used at this moment (lands already tapped, cards in graveyard and exile), and the indexes above.

Update 2026-12-16: this is why John's pod (Abdel Adrian blink, Runo, Zagorka tokens, Quark) averaged 350 s a game
with 24% draws. Played locally, 4 of 16 games were timeout draws (wins about 90 s, draws 300 to 500 s): two were the
AI's attack decision on 200+ permanent boards, two were Scute Swarm at 400 to 750 copies, where every new copy
re-applies every static ability (`checkStaticAbilities` from `GameAction.changeZone`) and the next landfall doubles
them again. Patch 0026 decides attacks on wide boards in one group of creatures per opponent, and patch 0027 stops a
player getting tokens at 300 permanents (rule `token_cap`) and applies static abilities once per batch of triggers
(forge-notes). The same 16 games of the pod with both: 0 draws (was 4), 144 s a game. Still open:
`GameActionUtil.getAlternativeCosts` runs `checkStaticAbilities` twice for each card in hand on such boards, and every
crack-back prediction on a 200-permanent board takes seconds. Patch 0029 (2026-12-17) asks each block question once per group of
identical tokens; patch 0030 checks the danger once per group of chump
blocks on wide boards (pod 159 s → 138 s a game). Still open: `makeTradeBlocks` re-checks `lifeInDanger` after each trade.

### KI-35 · Forge AI · storm decks are played as unrelated spells
Found 2026-12-16 (John: storm decks win less than the rest). In a 9-deck 1v1 round robin the Codie storm
deck won 33%, last. 49 of its 72 storm spells were the first spell of the turn (no copies), 15 of 52
rituals were the last spell of the turn (mana lost), and Faithless Looting, Windfall, Dark Deal and
Reforge the Soul sat in hand for 137 castable turns (Forge marks the first three `AI:RemoveDeck:All`;
Wheel of Fortune and Reforge the Soul need 2 or fewer other cards in hand). Forge reads the deck as ramp:
its storm plan needs 8+ rituals and one-mana cantrips, its storm kill check says no with more than one
opponent, and the storm theme in deck hints isn't passed to Forge. Swapping the unplayable cards, storm
hints and `MIN_COUNT_FOR_STORM_SPELLS=4` each left it at 19 to 27% over 48 games (27% unchanged). Needs a
Commander storm planner. A second storm deck (lightn2, Ral, Monsoon Mage: cheap cantrips and engines)
won 31% of 108 games: fewer storm cards went first (3 of 74), but Grapeshot copies went at tokens and
Past in Flames and Mizzix's Mastery (both `AI:RemoveDeck:All`) stayed in hand. Plan in the "Evening out AI win rates across archetypes" doc.
2026-12-16: Forge patch 0017 (Commander storm turn, `ai_storm_plan`) keeps storm cards and rituals for a turn that
goes off and aims Grapeshot copies at a player (puzzles `storm-01`, `storm-02`). Benchmark: spellslinger 29% → 38%,
storm 36% → 38% (within noise). Still open: loot and wheels (`AI:RemoveDeck:All`), Past in Flames, Codie's free casts.
2026-12-17: John's Ral deck (KI-F37): Mizzix's Mastery, Finale of Promise and the "discard to draw two" spells are now
cast, and Ral flips into the planeswalker only with 5+ loyalty.

### KI-36 · Forge AI · non-combat archetypes win much less
Found 2026-12-16, same round robin (6 games a pair, 222 games): 214 of 220 wins were combat damage, and
the decks built to win another way finished last (storm 33%, blink 35%, wizards 35%, reanimator 40%;
elves 83%). The low decks also hold the most cards Forge marks as AI-unplayable (wizards 11, blink 6,
storm 6) and leave the most castable spells in hand.
2026-12-16: without look-ahead Forge never casts a flagged card at all. Forge patch 0018 casts flagged creatures,
artifacts and enchantments and Faithless Looting with spare lands: wizards 26% → 38%, spread 0.48 → 0.33
(`archetypes-forge-default-11.json`). Flagged instants and sorceries (Windfall, Past in Flames, Rakdos Charm,
Spelltwine) are still never cast.
2026-12-16: Forge patch 0020 (`ai_flagged_spells`) casts Windfall when it draws 3+ cards beyond the hand and Past in
Flames when 2+ graveyard spells can be cast again (puzzles `flagged-01`, `flagged-02`). In the archetype benchmark
Windfall was cast 3 times and Past in Flames twice; one game changed (`archetypes-forge-default-13.json`). Rakdos
Charm, Spelltwine and Dark Deal are still never cast.
2026-12-16: the storm plan held storm cards that only help an attack (Empty the Warrens, Haze of Rage,
Spreading Insurrection: 0 of 27 draws cast) for a second main phase; Forge patch 0021 casts them before combat.
Patch 0022 (`ai_card_logic`) casts Creative Technique and Surge to Victory (0 of 25 draws cast). Benchmark
(`archetypes-forge-default-14.json`, before the merge with PR 40): spellslinger 36% → 38%, wizards 38% → 40%,
storm 33% → 31%, stdev 0.127 → 0.123 (all within noise). Still never cast: Epic Experiment, Clone Legion,
Decree of Pain, Memory Plunder, Polymorphist's Jest, Spelltwine.
2026-12-16: the AI also never used a sacrifice outlet to finish a player; Forge patch 0019 does (puzzles
`lethal-06`, `lethal-07`), with no change in the benchmark's games.

### KI-37 · Puzzles · cards left in hand end in the graveyard
Found 2026-12-16. At the end of a puzzle the cards a player kept in hand are in its graveyard (Gray Ogre and
Lava Axe with 3 lands: the AI cast the Ogre and kept the Axe, which ended in the graveyard), so a hold-up
puzzle can't check that a card was kept. Not looked into yet; check what moves the hand when the turn limit
ends the puzzle.

### KI-38 · Tests · podLookaheadChangesLookAheadPlay can fail on CI
Found 2026-12-16 on PR 39: one of two engine jobs on the same commit failed ("the pod look-ahead changed none
of 3 games"); the other passed, and it passes locally. Look-ahead rollouts are cut by a time budget, so on a
slow runner the three short games can come out the same with the rule off and on. A re-run passed. Fix:
more seeds or longer games, or compare the look-ahead's scores instead of the plays.

### KI-39 · App · games per hour counts time the app was closed
Found 2026-12-16 while adding games per hour to the run page. The rate is games finished divided by the time
since the run first started, so a run that was paused by closing the app shows a lower rate than it really
played at. Fix when it matters: keep a running total of playing time per run (needs a column).

### KI-40 · Forge AI · paid-cost abilities with an exile-for-mana or pump effect
Found 2026-12-16 while fixing KI-F28; discard and graveyard-exile costs fixed in KI-F30, dig, mill and damage to each
creature in KI-F31, mana from a sacrifice in KI-F32. Still left to Forge's own AI: Food Chain (mana from a creature
exiled from the battlefield; the payment code's sacrifice checks only know sacrifices), pump or animate abilities
(Falkenrath Aristocrat's counter for a Human, Evereth, Slumbering Tora), digs for a kind of card or onto the
battlefield (Smelting Vat, Memorial Vault), counters other than +1/+1 (Necropolis, which Forge's AI already uses), and
exiling from the top of the library (Phyrexian Devourer). None is in the sample or benchmark decks.

### KI-41 · App · "Application error: a client-side exception" on the deck page (Windows)
Found 2026-12-16 (John's tester, v0.25 on Windows, in the app's own window): the blank Next.js
"Application error: a client-side exception has occurred while loading 127.0.0.1" screen comes up whenever
he changes card tags on a deck. Not reproduced: the v0.25 and v0.26 Linux builds, driven in Chromium through
every page and through themes, card tags, deck type and saving on four decks (also with page text rewritten
the way browser translation does), never crashed. The app window has no console, so there was nothing more
to go on. Changes so far: a page that throws now shows "Something went wrong on this page" with the error,
the page, the version and a short stack, plus Try again, Reload and Copy details (`web/app/error.tsx`,
`global-error.tsx`, `components/crash.tsx`); the page is marked `translate="no"`; pages are served with
`Cache-Control: no-cache` and the hashed `/_next/static/` files as immutable, so a page cached by the old
version can't ask for scripts an update removed (a page whose code fails to load reloads once by itself).
Next: get the copied details from the tester on the next build and fix the cause.

### KI-42 · Forge AI · doesn't run a blink combo loop (Abdel Adrian + Phyrexian Altar, Archaeomancer + blink spells)
Found 2026-12-17 (John's Abdel Adrian blink deck). The deck wins by looping: Abdel exiles the board for Soldier
tokens, Phyrexian Altar sacrifices tokens for mana and then Abdel himself, everything comes back (Peregrine Drake
untaps lands, Archaeomancer returns a blink spell, Altar of the Brood mills each opponent), and Abdel is recast or
blinked again until the opponents are milled out or Thassa's Oracle wins. Forge's AI plays each card on its own
merits and has no plan for a loop: in 40 games it never activated Phyrexian Altar, and it blinked Abdel more than
twice in a turn only 4 times. Needs a combo planner for repeatable loops (like `AlurenPlan`), not per-card fixes.
Update 2026-12-17 (KI-F35): with the combo listed in the deck hints (Abdel Adrian + Phyrexian Altar + Peregrine Drake)
the AI now goes round it: in a puzzle Abdel is cast three times in a turn instead of once. Update 2026-12-17
(PR 52): when no single step gains, the search now looks two steps ahead, tries instants the AI would hold back,
aims targets at the combo's own cards and counts a blink spell in the graveyard as in reach. Archaeomancer +
Ghostly Flicker + Peregrine Drake now goes round (Flicker cast 10+ times, the opponent milled out;
`ComboLoopTest.archaeomancerAndGhostlyFlickerMillOut`). Still open: the loop is only run when the deck lists it,
and instant-speed steps in an opponent's turn are not tried.

### KI-43 · Forge AI · instants cast in the AI's own upkeep and draw step
Found 2026-12-17 (John's Ral, Monsoon Mage storm deck, 20 four-player games). The AI casts instants such as Sazacap's
Brew, Demand Answers, Invoke Calamity and Opera Love Song in its own upkeep or draw step (30 casts in 20 games, still
about as many after KI-F37), before it has drawn for the turn and away from the main-phase storm turn. Not looked into yet.

### KI-44 · Web · the run page scrolls sideways at 375 px while "cancel anyway?" is showing
Found 2026-12-17 on PR 55's "App downloads" CI (package, ubuntu): the browser smoke test failed with "phone cancel
confirm: page scrolls sideways (508 > 375)". The check only runs when the games are still acting 5 s after "Cancel
run", so it depends on timing: the same job passed on the next commit, and PR 55 changes no web code. Something on the
run page is 508 px wide at that moment (the confirm box, or the partial report and game list that a run in progress
can show by then). Not reproduced yet: this container can't download the card data the app needs.

### KI-45 · Forge AI · Ghostly Flicker is never cast unless a combo lists it
Found 2026-12-17 (public storm and blink decks, `data/decks/public/`). The EDHREC average Brago, King Eternal and Roon
of the Hidden Realm decks drew Ghostly Flicker in 5 of 24 games and never cast it, with and without the blink fixes
of PRs 50 and 51, even with 3 lands open and Sun Titan, Soulherder and Felidar Guardian on the table. Its script says
`AI:RemoveDeck:All`, and the patch that casts AI-unplayable cards covers creatures, artifacts and enchantments, not
instants. The combo loop (KI-42, PR 52) casts it only when the deck's hints list the combo.

### KI-46 · Forge AI · Abdel Adrian still exiles Panharmonicon and Teleportation Circle
Found 2026-12-17 (EDHREC average Abdel Adrian deck with Far Traveler, 12 four-player games). After PR 51 Abdel no
longer takes the Background (Far Traveler: 15 exiles before, 0 after) or cards that trigger on others entering (Soul
Warden: 53 before, 0 after), but he still takes engines of other kinds: Panharmonicon (142 times) and Teleportation
Circle (145), which then sit in exile until Abdel leaves. Static ETB doublers and end-step blinkers should count as
engines too.

### KI-47 · Forge AI · an optional blink loop never stops (Abdel Adrian + Restoration Angel)
Found 2026-12-17 (same deck). With Abdel Adrian, Restoration Angel and Flickerwisp on the table, an end-step blink
starts a loop: Restoration Angel blinks Abdel, the cards Abdel held come back, Abdel exiles them again and the Angel
returns to blink him once more. Each "may" is answered yes forever (103 and 152 Abdel triggers in one turn), so 2 of 12
games ended on the CPU time limit or as a Forge draw (`IntentionalDraw`), both before and after PRs 50 and 51. The AI
needs to stop a loop once a round gains nothing new (like the combo loop search of KI-42), or Forge's loop rule to end
it sooner.

### KI-48 · Forge AI · a big storm turn can run past the game time limit
Found 2026-12-17 (EDHREC average Ral, Monsoon Mage deck, 12 four-player games, after PR 55). One game timed out in
round 9 in the middle of a storm turn: Storm-Kiln Artist made 92 Treasures and Solve the Equation was cast 48 times
(copied with Reiterate) while Birgi and Ral, Crackling Wit triggered on each spell, without the turn ever reaching a
kill. The AI has no idea when a mana loop is "enough" and should switch to the win (Grapeshot, Brain Freeze).

### KI-49 · Forge AI · Ral, Leyline Prodigy uses -2 at once and rarely lives
Found 2026-12-17 (same Ral deck, after PR 55). Ral now always flips with 5 or 6 loyalty (11 of 11 flips; before PR 55,
15 of 20 flips entered with 3 or 4), but 5 times out of 11 the AI used -2 right away and Ral left the battlefield in
the same round; 10 of 11 Prodigies died. The +1 was used 4 times. A planeswalker the deck depends on should be
kept above 3 loyalty when opponents have attackers.

### KI-53 · Forge AI · Demonic Pact's controller can choose to lose while another mode is left
Found 2027-01-01 (`DonateTest`). With "draw two cards" and "4 damage" used and the only opponent's hand empty, the AI
chose "You lose the game" rather than the discard. `CharmAi` picks among the modes its own AI approves and falls back
on any legal one. Worked around for donate decks only: the Pact is given away with two modes left.

### KI-54 · Forge AI · exchanges of a chosen own permanent are used only by donate decks
Found 2027-01-01. Puca's Mischief, Vedalken Plotter, Daring Thief and similar ("exchange control of target permanent
you control and ...") never trade for a deck without the donate theme: `SpellAbilityAi.doTrigger` counts the second
target's candidates before the first is chosen, and the first step aims at the AI's best card. `DonatePlan.exchange`
does it for donate decks.

### KI-55 · Forge AI · a Zedruu deck draws its whole library in very long games
Found 2027-01-02 (24 four-player games with the donate theme): lost to an empty library in 3, in rounds 20 to 24.
Zedruu's draw isn't optional, so every permanent still under another player's control costs a card a turn.
`DonatePlan` stops giving spare cards when the library would last fewer than eight turns, but still gives harmful cards
and doesn't count that gifts made earlier go on drawing. It also never takes a gift back to slow the draws.

### KI-56 · Forge AI · the combo loop can keep a finished game in memory
Found 2027-01-02 by reading the code (patch 0034). `ComboLoop.TurnLog.marked` holds the card a sacrifice step marked,
and through it the game; if the game ends right after that step, the weak map can never drop it. Not seen in practice,
and engines are replaced before it could add up (KI-F50).

## Fixed

### KI-F50 · Sim · a long run turned into draws once engines ran out of memory
Found 2027-01-02 in John's 10,000-game run (8 engines, 69% draws). The logs show about 6,700 games crashed with
`OutOfMemoryError`, on 7 of the 8 engines. Three things added up:
1. A replacement effect's ability keeps the board from when it last ran, and each snapshot of the board copied that
   ability with its board. So every time a token doubler (Doubling Season) ran, the new snapshot held all the earlier
   ones. With a board of Scute Swarms one game filled the 3 GB heap. Forge patch 0047 drops the old board from such copies.
   A test game that had filled 2 GB and stuck now finishes in 46 s.
2. Forge's global `AiCache` kept the last game until an AI next played, so that game stayed in the full heap and every
   later game crashed before its first turn. The bridge now clears it after each game (`GameRunner.forgetGame`).
3. Nothing replaced a broken engine. Now a game that crashes on an engine that has played others is played once more on
   a fresh one (same seed), and engines are replaced after 200 games or when half the heap stays full after a
   collection (`EngineHealth`). A crash on a fresh engine too is still recorded as an engine error.
The report also says how many draws were games the simulator stopped. `MemoryLeakTest`, `EngineHealthTest`,
`test_engine_restart.py`.

### KI-F49 · Forge AI · opponents didn't see what "can't lose" cards do (was KI-53)
Found 2027-01-01 with John's Lyra Dawnbringer Angels deck (60% in his four-player runs). Removal and `ThreatScore` rated
Platinum Angel, Herald of Eternal Dawn and Darksteel Angel by stats and mana value only, even when removing one would
make its controller lose at once. Forge patch 0045 (`forge.ai.CantLose`, with rule `ai_alt_wins`) removes such a card
first then; see `docs/forge-notes.md`. `CantLoseTest`.
It isn't why that deck wins. With AI `forge-default-33`, seed 77, 72 games each against elves, dragons and wizards,
changing only card scripts: 48 wins as is, 49 without the "can't lose" text, 45 also without the Test of Endurance and
Angel of Destiny wins, 35 without lifelink (paired sign test against as is: p = 1, 0.51, 0.02). The text kept the deck
alive in 1 of the 72 games, which it then lost.

### KI-F48 · Forge AI · opponents ignored cards that win the game by themselves
Found and fixed 2027-01-01 (John's Lyra Dawnbringer deck won with Test of Endurance one round after casting it). The
wins were legal: the card was checked at its controller's next upkeep with 50 or more life. But opponents saw a 4-mana
enchantment and spent removal on creatures, countered these cards no more than others, and always took the card Peace
in Our Time offers, which gives its controller a counter. Forge patch 0043 (`forge.ai.WinThreat`, rule `ai_alt_wins`)
answers them by how close they are: see `docs/forge-notes.md`.
Measured with six copies of Test of Endurance in the deck (72 four-player games, same seeds): it won 18 of the 40 games
it was in play before and 13 of 41 after, and left the battlefield 16 times before and 29 after. The deck's own win rate
didn't change (47 of 72 both times). In nearly all the wins left nobody held an answer they could cast; in one, Nullmage
Shepherd (tap four creatures: destroy an enchantment) stayed in hand, since only enter triggers and spells are seen as
answers before they are in play.
With the real list (one copy) it came down in 2 of 48 games and won one, before and after, so it is not
why that deck wins so often (34 and 33 of 48). Decks without such cards play the same (16 of 16 games identical), so
the forge-default-33 benchmarks still stand. `AltWinTest`, puzzles
`altwin-01` and `altwin-02`.

### KI-F47 · Forge engine · a tester lost although lifelink should have saved them: not a bug (was KI-52)
Reported through John and closed 2026-12-30 (PR 68): not reproduced, and taken to be a correct loss. Forge adds lifelink's life before it takes off the
damage of the same step (`GameAction.dealDamage`) and checks for 0 life after both, so lifelink does save the player:
`LifelinkTest` covers an unblocked attacker, trample, lifelink from another card, four players and noncombat damage.
Losses that look like this but follow the rules: first strike damage kills before regular lifelink damage is dealt (the
play log now says "first-strike combat damage"); "whenever this deals damage, you gain that much life" (Spirit Link) is
a trigger and comes too late; 21 commander damage and poison ignore life.

### KI-F46 · Forge AI · took big hits with spare token blockers idle (was KI-50)
Found and fixed 2026-12-30 (John's game: 8 Zombie and 4 Treefolk tokens, 40 life, 8 attackers, one block, 33 damage).
`AiBlockController` makes chump blocks only while combat would end below 4 life (`AI_IN_DANGER_THRESHOLD`) and stops at
the first block that gets it back there, so what a token is worth against the damage it stops was never compared. Forge
patch 0042 (`forge.ai.TokenBlocks`, rule `ai_token_blocks`, on by default) compares them at any life total: see
`docs/forge-notes.md`. The same combat now ends at 32 life instead of 7. Only tokens do this; nontoken creatures
still chump only in danger. `TokenBlocksTest`, puzzle `block-01-spare-tokens`.

### KI-F45 · Forge AI · one attacker it couldn't gang-block cancelled every other gang block (was KI-51)
Found and fixed 2026-12-30. In `AiBlockController.makeGangBlocks` an attacker with fewer than two usable blockers hit
`return` instead of `continue`, so attackers after it were never considered for a double or triple block. Three Grizzly
Bears double-blocked Axebane Beast in 7 of 30 tries, and in 0 of 30 with an Air Elemental attacking beside it (7 of 30
since Forge patch 0041). `TokenBlocksTest`.

### KI-F44 · Forge AI · "cast early" did nothing on lands
Reported by John and fixed 2026-12-30: a tagged Field of the Dead stayed in hand while Islands were played. The tag only
set how early a spell is tried, and the AI picks its land drop elsewhere (`chooseBestLandToPlay`, `LandPlanner`), by
colours, whether the land enters tapped, and mana, never by its trigger. A tagged land is now played before untagged
ones, tapped or not (Forge patch 0040, AI_VERSION forge-default-32), even if that delays a spell. `LandTagTest`.

### KI-F43 · Forge AI · card tags did nothing on two-faced cards
Found and fixed 2026-12-29 while adding the "Tutor for this" tag. The deck names a two-faced card "Front // Back" and
Forge by its front face, and `DeckHints` looked tags up by Forge's name only, so a tag on such a card (Agadeem's
Awakening // Agadeem, the Undercrypt) was saved and never used. `DeckHints.tagsOf` now finds it by the front face too
(combos already did). `DeckHintsTest`, `TutorTagTest`.

### KI-F42 · Replay · a dead player's cards stayed on the board, stolen creatures included
Found and fixed 2026-12-22. When a player leaves a game that goes on, everything they own leaves with them
(CR 800.4a). Forge does this right: owned cards go whoever controls them, cards the dead player had stolen
go back, and ones they had reanimated are exiled (`EngineTest.stolenCreaturesLeaveWithTheirOwner`; in 8
four-player games no board snapshot after a death listed a dead player's creature). But Forge logs no zone
change for the owned cards, so the replay and live boards kept them. `runs/replay.py` now removes them at
`player_eliminated`, which also corrects games already saved. The loss that ends the game leaves the final
board up, as Forge does. Display only: results and stats were never affected.

### KI-F41 · Forge AI · the AI retried a cast that can't work up to 999 times in a row
Found and fixed 2026-12-29 while testing the 45 s inactivity limit (KI-17). With the card Flashback in hand and spells
in the graveyard, `castsFlaggedSpell` (patch 0020) approves it without choosing a target, so the cast fails. Forge
notes the failure, but only `canPlaySa` looked at the note and our own approvals skip it, so the AI picked Flashback
again until Forge's 999-try cap, then passed without casting anything else. On a big storm board that took about 30 s
each time, twice in a row, with nothing happening: one of 24 test games timed out that a longer limit let finish.
Patch 0038 skips a cast that failed this turn (`StormDeckTest.aCastThatFailedIsNotTriedAgain`). Still open: choosing
a target for Flashback, so that it is cast.

### KI-F40 · Sim · a game ended "without a winner (error)" once an opponent whose commander had dealt damage was out
Found 2026-12-17 (a tester's four-player game with John's Abdel Adrian deck "Ouch that Hertz", round 13, right after a
land drop), fixed the same day (patch 0037). The player had taken commander damage from Obuun, Mul Daya Ancestor, and
Obuun's player was already eliminated, so Obuun had left the game with them (CR 800.4a). Forge's game copier copies each
player's commander damage and threw "Couldn't map" for the gone commander. The combo loop (patch 0034) scores the real
game before each step with Forge's evaluator, which copies the game, outside any catch, so the throw ended the game.
Reproduced with a stand-in Abdel blink deck against three sample decks: 1 of 16 games ended this way. Game copies now
skip the commanders of players who have left the game (their damage and casts no longer matter), and a failure inside
the combo loop is logged and the AI plays on without it. The same 16 games now all finish. Test:
`EliminatedCommanderTest` (a game copy and a combo-loop step after the commander's player has lost).

### KI-F39 · Sim · replay test failed now and then: test card ids came from hash()
Found 2026-12-17 on PR 57's CI, fixed in the same PR. The play log and replay tests gave each card the id
`hash(name) % 1000`, and Python changes string hashes on every run, so about one run in a thousand two cards
shared an id and `test_stolen_cards_sit_under_their_controller` lost Authority of the Consuls
(`PYTHONHASHSEED=729` reproduces it). The ids are now `zlib.crc32` of the name, the same on every run.

### KI-F38 · Forge AI · never used Niko, Light of Hope's {2},{T} ability
Found and fixed 2026-12-17 (Forge patch 0036, PR 57). The card script was complete, but `ChangeZoneAi` only read the first
step after the exile to tell a blink from removal. Niko's next step makes the Shards copies (a Clone), and the
return comes after that, so the exile was read as removal; with only the AI's own creatures as legal targets, it
was never used. Now an exile counts as a blink when any later step sets up a delayed trigger that returns the card
from exile to the battlefield, and the AI blinks its own ETB creatures with it after combat. `BlinkTest`: Niko blinks
Mulldrifter (draws two) and leaves Grizzly Bears alone.

### KI-F37 · Forge AI · a Ral storm deck flipped its commander too early and never cast five of its cards
Found and fixed 2026-12-17 (John's Ral, Monsoon Mage storm deck: 4 wins in 20 four-player games against the elves,
dragons and wizards samples). Following every play turned up: (1) whenever Ral won a coin flip the AI turned him into
Ral, Leyline Prodigy (Forge's AI says yes to every optional exile), mostly after the first spell of the turn, so he
entered with 3 loyalty: 45 flips, 38 deaths, Ral cast 80 times, and the +1 was never used (Effect's AI has no logic
for a lasting cost reduction). A creature that may come back transformed into a planeswalker now waits until it
would enter with 5 loyalty (`ChangeZoneAi.transformsIntoWeakPlaneswalker`), and a planeswalker's plus ability whose
effect Forge can't judge is used in the first main phase (`EffectAi.isPlusLoyalty`). (2) "You may discard a card or
sacrifice something; if you do, draw two" spells were never cast: Witch's Mark (0 of 8 games, 20 castable turns
held), Vision of Love (0 of 10) and Highway Robbery (0 of 6; plotted 5 times and never cast from exile). They are
now cast with a spare card to discard, an artifact token to sacrifice, or eight lands, in that order
(`CardLogic.payToDrawChoice`, also used by Generic Choice with no AI logic). (3) Finale of Promise (0 of 5, 15
castable turns held) now casts the best instant and sorcery from the graveyard, X as small as they allow. (4)
Mizzix's Mastery (`AI:RemoveDeck:All`, 0 of 6) copies a graveyard spell of mana value 3 or more, or overloaded with
4 or more to cast again. Patch `forge/patches/0035-storm-deck-plays.patch`, tests `StormDeckTest`. Replaying the
same 20 games: Ral flipped 24 times (with 5 to 25 loyalty), died as a planeswalker 16 times and was cast 55 times;
the +1 was used 16 times and the -8 4 times; the five cards were cast or copied 40 times; turns ending with 5 or more lands
untapped fell from 28 to 15, and turns with 6 or more spells cast or copied rose from 14 to 26. The deck won 5 of 20 (4 before).

### KI-F36 · CI · engine check failed when Maven Central dropped a download
Found 2026-12-17 on the `main` push after PRs 49 to 53, fixed the same day (this PR). New Forge patches change the
cache key, so the engine job rebuilt Forge from an empty Maven cache, and one request to Maven Central failed
("Failed to read artifact descriptor for org.apache.maven.wagon:wagon-ftp:jar:3.5.3"); the same file downloads
fine a minute later. `scripts/build-forge.sh` now asks Maven to retry each request and retries the whole Forge
build up to three times, keeping what was already downloaded.

### KI-F35 · Forge AI · a listed combo was put together but its loop wasn't run
Found 2026-12-17 while adding combos to the deck hints (Forge patch 0033), fixed the same day (patch 0034, PR 52).
The AI put a listed combo together but then played on with its ordinary heuristics, so a loop was only repeated
when each step was something it would do anyway: Forge's own Splinter Twin logic stopped after about fifteen
copies of Pestermite (an opponent at 40 survived at 18), and Abdel Adrian was cast once a turn. Now, once a card of
a listed combo is on the battlefield and the rest are there, in hand, in the command zone or exiled (under Abdel),
the AI tries every step it could take with a card of the combo in a copy of the game (abilities, mana abilities
with each creature of the combo as the sacrifice, casts from hand or command zone) and takes the one that gains
most (opponents' life and library, attackers with haste, untapped lands, Forge's board score, with the combo's own
cards counted the same wherever they are). It stops when nothing gains, a state of the turn repeats, the attackers
already kill, or after 150 steps. Game copies now also return what an "exile until this leaves" card exiled
(Forge's copier dropped that link). Puzzles: `ComboLoopTest` (Twin kills from 40; Abdel cast three times).

### KI-F34 · Forge AI · Abdel Adrian exiled the deck's commander and engines; Peregrine Drake was never cast; Archaeomancer ignored the plan
Found and fixed 2026-12-17 (John's Abdel Adrian blink deck, "Ouch That Hertz": 0 wins in 20 four-player games
against the sample decks). Following every play turned up four misplays. (1) Abdel's "exile any number of other
nonland permanents until Abdel leaves" took everything Forge's bounce filter allowed, including the Candlekeep Sage
Background (25 times in 20 games; as a commander in exile it then went to the command zone and had to be recast),
Phyrexian Altar (16) and Altar of the Brood (4), which then missed every permanent coming back. Such an exile now
leaves out commanders, "Don't blink" cards, cards that trigger on other permanents entering, and sacrifice outlets
(`ChangeZoneAi.prefilterOwnListForExileUntilHostLeaves`). (2) Peregrine Drake was never cast (6 opening hands, 0
casts): `UntapAi` judged "untap up to five lands" before the cast, saw nothing tapped and said no, and
`checkETBEffects` then refused the spell (as KI-F18 did for Jyoti). "Untap up to N" triggers now always say yes.
(3) Archaeomancer took back the most expensive spell (Austere Command, Force of Negation); it now prefers the deck's
own cards with the highest play priority, so a Blink-theme deck takes back its blink spells. Patch
`forge/patches/0032-blink-deck-plays.patch`; tests `BlinkTest.exileUntilLeavesKeepsTheEngineOnTheBattlefield`,
`untapLandsTriggerDoesNotStopTheCast`, `blinkThemeTakesBackTheBlinkSpell`. Replaying the same 20 games with the
Blink theme: 2 wins, Altar of the Brood milled 374 cards instead of 33, the Drake was cast 7 times. (4) The loop
itself is still missing: KI-42.

### KI-F33 · Forge AI · a blink deck couldn't keep its blink spells off a card
Found and fixed 2026-12-17 (reported by John: still having problems with blink decks). The "Blink this"
tag (KI-F27) only said what to blink first; nothing said what never to blink, so Forge still blinked
cards that lose value by leaving (counters, auras, a token-making engine) whenever it valued them most.
There is now a **Don't blink** card tag (`DontBlink`, `forge/patches/0031-dont-blink.patch`): the AI's
blink spells and abilities never pick a tagged card it controls by choice, and a forced blink
(Flickerwisp's enters trigger) takes one only when nothing else can be targeted. A card can't carry both
blink tags (`BlinkTest.dontBlinkTagIsLeftAlone`, `blinkWithOnlyDontBlinkTargetsIsNotCast`).

### KI-F32 · Forge AI · mana abilities sized by the sacrificed permanent never made mana
Found 2026-12-16 (KI-40). Priest of Yawgmoth, Red Priest of Yawgmoth, Soldevi Adnate, Illuminor Szeras and Slobad add
mana equal to the sacrificed permanent's mana value, which reads 0 before the cost is paid, so the payment code
skipped them as abilities that add nothing ("wrong gamestate for variable amount") and its test payment predicted no
mana. Forge patch 0028 (`ManaSacrifice.withPreview`, same rule) puts the permanent the AI would sacrifice in the
ability's paid list while the payment code reads the amount: the source choice, the test payment's predicted mana,
the mana estimate for planning and the most mana a source can add. Which permanent to give up, and whether the spell
is worth it, stay with `ManaSacrifice`. Tests `EngineTest.szerasSacrificesForManaToCastABiggerCreature`
(fails with the rule off), `priestOfYawgmothSacrificesAnArtifactForMana`. Archetype benchmark: the same 168 results
(`archetypes-forge-default-21.json`; AI_VERSION forge-default-21).

### KI-F31 · Forge AI · sacrifice abilities that dig, mill or damage every creature
Found 2026-12-16 (KI-40). Eye of Yawgmoth (look at cards equal to the sacrificed creature's power, keep one), Altar of
Dementia (target player mills that many) and Bloodfire Infusion (that much damage to each creature) read their amount
as 0 before the sacrifice, like KI-F28. Forge patch 0025 adds these effects to `PaidCostPreview`: the best of X cards
is worth a card plus 10 for each extra card to choose from (up to 6), milling an opponent 2 a card (an opponent milled
out counts as a kill), and damage to each creature the value of every opponent's creature it kills minus the AI's own.
So the AI keeps a Craw Wurm rather than dig with it, but digs with a creature it means to sacrifice anyway, and
sacrifices an Altar's creature only when it is about to die. Tests `EngineTest.bloodfireInfusionWipesTheirBoard`
(fails with the rule off), `eyeOfYawgmothDigsWithADoomedCreature`. Archetype benchmark: the same 168 results
(`archetypes-forge-default-19.json`; AI_VERSION forge-default-19).

### KI-F30 · Forge AI · abilities sized by a discarded card or a card exiled from the graveyard
Found 2026-12-16 (KI-40). Pyromancy (damage equal to a random discard's mana value), Stormscale Anarch, Land's Edge and
Dread Defiler (life loss equal to the power of a creature card exiled from the graveyard) read their amount as 0 before
the cost was paid, the same as KI-F28. Forge patch 0024 extends `PaidCostPreview` (same rule, `ai_paid_cost_abilities`)
to a cost that discards one chosen or random card or exiles one card from the AI's graveyard: a card in hand is worth
60 (a land 15 once 6 lands are in play), one in the graveyard 10; for a random discard the trade with the median card of
the hand must gain. The AI then pays with the card it weighed (`AiCostDecision`). In the test position Land's Edge and
Stormscale Anarch now activate. Tests `EngineTest.pyromancyThrowsTheBigCardAtTheBestCreature`,
`dreadDefilerExilesTheBiggestCreatureForTheKill` (both fail with the rule off), `landsEdgeDiscardsASpareLandForTheKill`.
Archetype benchmark: the same 168 results (`archetypes-forge-default-18.json`; AI_VERSION forge-default-18).

### KI-F29 · Tests · idleTurnUnderTheBackstopIsNotStopped can fail on CI
Found and fixed 2026-12-16 on PR 44: one of two engine jobs on the same commit failed with "round 7 made no progress
for 2 s of CPU time (stuck turn)"; the other passed. The test sleeps 4 s in round 2 under a 2 s per-turn CPU
limit to check that waiting isn't counted, but it asserted that the game never timed out at all, so an
ordinary later turn that really used 2 s of CPU on a slow runner failed it. Fixed on PR 44: the test now
fails only if the game was stopped at the slept turn (round 2 or earlier).

### KI-F28 · Forge AI · Jarad, Golgari Lich Lord never used its drain
Found 2026-12-16 by a tester of John's. Jarad's drain is "equal to the sacrificed creature's power" (`Sacrificed$CardPower`),
which reads 0 until the cost is paid, and the AI only pays a sacrifice cost when the script names a preference
(`AIPreference:SacCost`) or a creature is marked `SacMe`; Jarad has neither, and Life Lose's AI holds a non-lethal drain
anyway. The same stopped 80 cards in Forge whose ability is sized by the permanent the cost sacrifices: in a test
position (their card, 15 lands, three creatures, an artifact, an opponent on 5) the AI activated 9 of them. Forge patch
0023 (`forge.ai.PaidCostPreview`, rule `ai_paid_cost_abilities`, on by default) weighs each permanent it could
sacrifice, the effect counted as if that one were sacrificed (an opponent's life 20 points a life on the creature
evaluator's scale, a card 60, a +1/+1 counter 20, a kill 1000) against what keeping it is worth (nothing when it is
about to die), pays with the best and activates when the trade gains: at once for a kill or a doomed permanent, otherwise
in its own second main phase or the end step before its turn. Commanders are never given up. With it the same test
position activates Jarad, Brion Stoutarm, Bosh, Bloodshot Cyclops, Imskir Iron-Eater, Airdrop Condor, Barrage Tyrant,
Blood-Chin Fanatic, Ayara, Gowron, Greater Good, Shadowheart, Tom, Bert, and William, Ghitu Fire-Eater, Skarrgan
Skybreaker and Hellhole Flailer, and keeps a creature worth more than the effect (Jarad keeps a Grizzly Bears against
one opponent on 40; in a four-player pod it trades a Craw Wurm for 18 life). Tests `EngineTest.jaradDrainsForTheKill`
(fails with the rule off), `jaradDrainsAPodWithABigCreature`, `jaradKeepsACreatureWorthMoreThanTheDrain`,
`boshThrowsAnArtifactAtACreature`; puzzle `lethal-08-jarad-drain` (AI_VERSION forge-default-17). Archetype
benchmark (`archetypes-forge-default-17.json` against `-14`): one game changed (wizards 40% → 43%, blink 57% → 55%),
storm's non-combat wins 1 → 4, stdev of win rates 0.123 → 0.119, all within noise: the precons hold few of these cards. Other costs and
effects: KI-40.

### KI-F27 · Forge AI · blink spells picked by card value alone, and a deck couldn't say what to blink
Found and fixed 2026-12-16 (reported by John: "a big issue with the blink archetype"). Forge's blink AI
(`ChangeZoneAi.isPreferredTarget`) only blinks the AI's own cards that Forge sees an enters trigger on,
and of those it takes the creature it values most (Cloudshift with Mulldrifter and Wood Elves out always
took Mulldrifter), whatever the deck is built around. There is now a **Blink this** card tag (`BlinkMe`,
`forge/patches/0013-blink.patch`): a tagged card is blinked first, and is a blink target even when Forge
sees no enters trigger on it. There is also a **Blink** theme, which casts blink spells and creatures with
an enters trigger sooner (PR #37, `BlinkTest.blinkTagPicksTheTarget`).

### KI-F26 · Forge AI · a blinked commander went to the command zone instead of coming back
Found and fixed 2026-12-16 (reported by John). A blink that returns the card later (Otherworldly
Journey, Flickerwisp: "at the beginning of the next end step") leaves the commander in exile until then,
and CR 903.9a lets its owner move it to the command zone when state-based actions are checked. Forge's
AI answered yes to every such question (`SpellAbilityAi.confirmAction`'s default), so the commander went
to the command zone and had to be recast with tax. The AI now says no when a delayed trigger will put the
card onto the battlefield (`PlayerControllerAi.willReturnFromExile`, patch 0013). Blinks that return at
once (Cloudshift, Ephemerate) were never affected: the card is back before state-based actions are
checked (PR #37, `BlinkTest.commanderBlinkedUntilTheEndStepComesBack`).

### KI-F25 · Replay · effects and cast commanders showed as cards in the command zone
Found and fixed 2026-12-16 (reported by John: cards seemed to move to the command zone). Not an engine
bug; only the replay and live boards were wrong, in two ways. Forge keeps its effects (a regeneration
shield, Intet's "may play", The Monarch) as objects in the command zone, and the board only hid those
named "... 's Effect", so "Rhys the Exiled's Regeneration" or "Intet, the Dreamer's Effect — May Look"
showed as a card in the command zone for the rest of the game. And a commander cast from the command
zone stayed there while it was on the stack. In 24 four-player games of the sample pod, 3 effects sat
in a command zone for 550 steps and the commanders showed twice in 24. The bridge now marks effects
(`"effect": true`, emblems excepted), `playlog.is_effect` also catches them in older logs (anything
created straight into the command zone that isn't an emblem), and a commander's command-zone stand-in
takes its real id before it moves (PR #35, `test_effects_stay_out_of_the_command_zone_and_a_cast_commander_leaves_it`).

### KI-F24 · Forge AI · Geralf, Visionary Stitcher never used its activated ability
Found 2026-12-16 by John in the released app. Geralf's token is as big as the sacrificed creature's
toughness (`Sacrificed$CardToughness`), and two things stopped the AI. `TokenAi` reads X before the cost
is paid, when it is 0, and refused a token of 0 toughness. And the AI only pays a sacrifice cost for a
creature when the card has a sacrifice preference (`AIPreference:SacCost`) or the creature is marked
`SacMe`, and Geralf has neither. Forge patch 0012 picks the creature to give up by what the trade gains:
the token's value (times X when X is the number of tokens) minus the creature's, keeping commanders, and
no activation when nothing gains. X is then counted from that creature. The same fix covers Ooze Garden,
Ghoulcaller Gisa, Korozda Guildmage, Tend the Pests and other tokens sized by a sacrificed creature's
toughness or power (AI_VERSION forge-default-9). In a test position the AI sacrifices a Wall of Stone
for an 8/8 Zombie and keeps a Serra Angel (`EngineTest.geralfSacrificesForAZombie`,
`geralfKeepsABetterCreature`). The AI still makes these tokens on an opponent's turn, as Forge does for
any token ability without haste.

### KI-F23 · Release · a release tagged with a capital V got no downloads
Found 2026-12-14 by John: release `V0.1` had only GitHub's source zips. The "App downloads" workflow
ran only for tags starting with a lower-case `v`. It now takes `V` too, and can be run by hand with a
release's tag to attach the downloads to a release that has none (`docs/releases.md`). The update
banner also reads `V` versions.

### KI-F22 · Engine · runs with two-faced cards failed, and one dead engine failed the whole run
Found 2026-12-13 by John on Windows: most 4-player runs failed and the rest were slow, and stopping a run
said 33 games were being played with 5 engines set. His logs showed four causes, all fixed:
- Decks name two-faced cards the Scryfall way, "Front // Back", but Forge knows transforming and modal
  double-faced cards by their front face only, so every game with Liliana, Heretical Healer or Aclazotz
  failed at once with "cards Forge does not know" (3,499 times). `GameRunner.forgeName` now falls back
  to the front face (`EngineTest.twoFacedCardsUseForgesNames`).
- An engine that died between games raised `BrokenPipeError`, which wasn't a `BridgeError`, so it ended
  the whole run. Writing to a dead engine is now a `BridgeError` with its exit reason, any other error in a
  game fails just that game, and the next game starts a fresh engine (`test_windows_runs.py`).
- A game's live log (what the pages count as a game being played) was opened before the game had an
  engine and removed only when the run's loop got round to saving it. With games failing in
  milliseconds, dozens piled up. The log now opens once the game has an engine and is renamed to
  `NNNN.ended.jsonl` the moment it ends; stale logs are cleared when a run starts or resumes, and a log
  Windows won't let us delete for a moment no longer fails the run.
- The download left out Forge's `res/deckgendecks`, which Forge reads while starting each engine (an
  error and a stack trace per engine). It's back in.
Java also now prints its own warnings to stderr instead of the protocol pipe
(`-XX:+DisplayVMOutputToStderr`), reads files as UTF-8 on Windows, and a stray non-JSON line is skipped.

### KI-F21 · App · a terminal window opened for every engine on Windows
Found 2026-12-13 by John on the first Windows test: starting a run opened one console window per Java
engine. The app runs from `pythonw.exe` without a console, so Windows gave each `java.exe` it started a
new one. The bridge now starts Java with `CREATE_NO_WINDOW` (`no_window_flags` in
`app/engine/bridge.py`, `test_bridge_no_window.py`).

### KI-F19 · App · games cut short by closing the app were saved as failed (was KI-15)
Found 2026-11-24, fixed 2026-12-13 (download version). With runs played inside the app, closing it
sets `SHUTTING_DOWN` in `app/workers/jobs.py` before the engines are stopped, so the games cut short
aren't saved and the run keeps its "running" status; the next start puts it back in the queue and it
resumes after its saved games (`test_closing_the_app_leaves_the_run_to_resume`).

### KI-F20 · API · sign-in emails and the shared engine had no limits (was KI-24, KI-25)
Found 2026-11-25, no longer applies 2026-12-13: the app runs on each user's own computer with no
sign-in, no email and no shared engine.

### KI-F18 · Forge AI · Jyoti, Moag Ancient was never cast from the command zone
Found and fixed 2026-12-01 (reported by John). Jyoti's ETB makes a Forest Dryad token for each time
you've cast a commander from the command zone, and the cast itself counts, so the first cast makes one.
But the AI judges the spell before casting it, when the count is still 0. Before casting a permanent,
Forge asks each of its ETB triggers whether the AI would run it
(`AiController.checkETBEffects`); `TokenAi.doTriggerNoCost` declined any token trigger whose X was 0, so
the whole spell scored `BadEtbEffects`. The count only goes up once Jyoti is cast, so the AI never cast
Jyoti at all. Jirina Kudro (same count), Wingmantle Chaplain and Lena, Selfless Champion (both count
creatures you control) hit the same check whenever their count is 0. Forge patch 0011 declines a 0
only for a paid X (`Count$xPaid`), where 0 is a real choice; a counted X of 0 is harmless
(AI_VERSION forge-default-8). In a test position the AI now casts Jyoti from the command zone with four
lands (`EngineTest.castsJyotiFromTheCommandZone`), and in 8 four-player games with Jyoti
as commander it cast Jyoti 1 to 4 times a game, and the first cast made one Forest Dryad.

### KI-F17 · Forge AI · The Reaper, King No More put its -1/-1 counters on its own creatures
Found and fixed 2026-11-29 (reported by John: the Reaper's steals never showed). Forge's script for The
Reaper's enter trigger (and Raven's Run's) has no `IsCurse$ True`, so `CountersPutAi` treated the -1/-1
counters as a boon and put them on the AI's own creatures, usually the Reaper itself. No opponent's
creature with a -1/-1 counter died, so the steal never triggered. Patch
`forge/patches/0010-m1m1-curse-scripts.patch` marks both scripts as curses, after an audit of every
targeted -1/-1 counter script (see `docs/forge-notes.md`; Gore Vassal is left able to target its own
side on purpose) (AI_VERSION
forge-default-7). In a test position the Reaper now shrinks Llanowar Elves and Grizzly Bears, the Elves
die, and they come back under the Reaper's controller (`EngineTest.reaperShrinksAndStealsOpponentsCreatures`).
The steal itself was always logged ("... returns to the battlefield from the graveyard under the control
of X"). Activated and triggered abilities in the play log now name their targets too.

### KI-F16 · Replay · toughness ignored counters and static abilities
Found and fixed 2026-11-29 (reported by John; was KI-18 item 3). The bridge only logged creatures' power,
in the combat and end-step snapshots, so the board showed the printed toughness: +1/+1 and -1/-1 counters
and effects like Maha, Its Feathers Night ("creatures your opponents control have base toughness 1")
never showed. The bridge now logs `card_stats` (current power, toughness and counters, public) whenever
they change on a permanent (Forge's counter and stats-changed events, which static abilities fire too),
and the snapshots carry toughness. The replay board shows the current P/T, in bold when it differs from
the printed one, and each counter kind as a badge (planeswalker loyalty and charge counters too). Games
played before the fix still show the old view. About 12% more events per game.

### KI-F15 · Sim · cancelling a run waited for the games in progress
Found 2026-11-24, fixed the same day. A cancel was only noticed after a game finished, and then the
batch waited for every game still playing (up to 10 minutes each in 4-player). The batch now checks
for a cancel every 2 s and kills the engines playing the current games; those games aren't saved. On
the run page, a cancel press waits 5 s and asks the user to confirm if any game acted meanwhile
(`GET /runs/{id}/activity` reports how long ago a live log was last written).

### KI-F14 · Replay · stolen cards showed on their owner's side
Found 2026-11-24 (in KI-18), fixed the same day. A card Tinybones' controller cast from exile, or any
stolen or reanimated-from-an-opponent permanent, showed on its owner's battlefield. Forge moves a stolen
permanent between battlefields without a zone-change event, so the bridge now logs the zone's player as
`seat` on every `zone_change` (the controller on the battlefield) and emits `control_change` when a
permanent moves to another player's battlefield. The replay board places cards by controller (and, for
older logs, moves creatures to the side the combat and end-step snapshots list them on), the play log
says "X gains control of Y" and "... under the control of X", and the board marks a card its seat doesn't
own with ⇄. Games played before the fix only get the snapshot correction, so a stolen non-creature still
shows on its owner's side there.

### KI-F13 · Scryfall · Secret Lair renamed printings weren't recognised
Found and fixed 2026-11-24, Phase 3. Printings that rename a card (Secret Lair and Universes Within,
Scryfall's `flavor_name`) came up as unknown cards, and Forge only knows oracle names anyway. The
oracle-cards file holds one printing per card, so `mtgsim cards sync` now also reads the unique-artwork
file into a `card_aliases` table (migration 0004). Parsing and saving a deck rewrites those names to the
oracle name (the API returns them as `renamed_cards`), and a deck saved before the fix gets an error
saying which oracle name to use. Re-run `mtgsim cards sync` once to load the names.

### KI-F12 · Sim · play log names a card's owner as the caster (Tinybones looked like the owner casting from exile)
Found and fixed 2026-11-24, Phase 3. Tinybones, Bauble Burglar exiled Tap's discarded Authority of the
Consuls, and the log then read "Tap casts Authority of the Consuls". Forge's script is right (only
Tinybones' controller may cast it, on their turn); the bridge's `spell_cast` event had no caster, so the play
log used the card's owner. The bridge now adds `seat` (the activating player) to `spell_cast` and
`ability_activated`; the play log uses it (falling back to the owner for older logs), and card stats count a
cast for a deck only when its owner cast it. PR 17.

### KI-F1 · Forge AI · nondeterministic attacker order
Found and fixed 2026-11-23, Phase 1. `AiAttackController` checked forced attackers on a thread pool,
so in 1 of 5 replays the attacker order differed. Fixed by `forge/patches/0002-deterministic-forced-attackers.patch`.

### KI-F2 · Forge engine · puzzle state applied asynchronously
Found and fixed 2026-11-23, Phase 1. Forge runs state changes inline only on threads named `Game...`,
so the bridge's puzzle setup raced the game. Fixed by naming all bridge threads `Game mtgsim ...`.

### KI-F3 · Forge engine · blockers event lists unblocked attackers as self-blocks
Found and fixed 2026-11-23, Phase 1. `GameEventBlockersDeclared` maps an unblocked attacker to
itself. The event logger now drops those.

### KI-F4 · Sim · turn-capped games could report a winner
Found and fixed 2026-11-23, Phase 1. A game the bridge stopped could still report a winner. Now any
bridge-ended game is a draw.

### KI-F5 · Sim · Forge "+" foil marker in card names
Found and fixed 2026-11-23, Phase 1. Converted precon lists carried a trailing `+`, so names didn't
match. The parser now strips it.

### KI-F6 · Build/CI · `app/runs` package missing from git
Found and fixed 2026-11-24, Phase 1. The `runs/` ignore rule, meant for batch output, also matched
`backend/app/runs/`, so CI couldn't import it. The rule is now anchored to `/runs/` and
`/backend/runs/` (PR #3, merged).

### KI-F8 · Sim · worker failed to start its engine pool
Found and fixed 2026-11-24, Phase 2. The first real run through the API failed because the bridge log
folder didn't exist yet. The worker now creates it. The failure path itself worked: the run was marked
failed and the user was emailed.

### KI-F7 · Build/CI · Forge poms unresolvable outside Forge's build
Found and fixed 2026-11-23, Phase 1. Forge's installed poms keep a literal `${revision}`.
`scripts/build-forge.sh` rewrites them.

### KI-F9 · Sim · a run was stuck "running" when its worker died (was KI-13)
Found and fixed 2026-11-24, Phase 2. A machine restart stopped the first 1,000-game acceptance run at
game 100 and left it `running` forever. Runs now record a heartbeat after every game. When a worker
starts, it re-queues runs whose heartbeat went quiet (more than 15 minutes) and runs still waiting in
the queue. `execute_run` claims a run atomically, so two workers can't both play it, and a resumed
run plays only the missing games. Seeds and seats depend only on the run seed and the game index, so
the result matches an uninterrupted run.

### KI-F10 · Build/CI · Docker build fails on a Windows checkout
Found and fixed 2026-11-24, Phase 2. Git for Windows checks files out with CRLF line endings, so
`scripts/build-forge.sh` failed in the Docker build with `/usr/bin/env: 'bash\r': No such file or
directory`. The patches and `forge/FORGE_COMMIT` would have broken the same way. A `.gitattributes`
now makes Git check out every text file with LF on every OS.

### KI-F11 · Sim · run progress froze behind one long game
Found and fixed 2026-11-24, Phase 2. The pool handed back games in request order, so while one game
ran towards its 10-minute limit the progress counter stood still, even though later games had
finished (John's local run looked stuck at 31/100). The pool now hands back each game as it finishes.
