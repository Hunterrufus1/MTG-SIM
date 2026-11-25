# Forge notes (Phase 0 spike)

Forge pinned for the spike: `Card-Forge/forge` @ `e8a73c8f` (2026-11-24, version 2.0.17-SNAPSHOT). Licence GPL-3.0.

## Build and run

- Build: `mvn -B -DskipTests -Dcheckstyle.skip -pl forge-gui-desktop -am install` (~8 min cold on 4 vCPU). Compiles at `--release 17`; ran fine on JDK 21.
- Sim: run from `forge-gui/` (it finds `res/` relative to the working dir):
  `java -Xmx6g -jar ../forge-gui-desktop/target/forge-gui-desktop-*-jar-with-dependencies.jar sim -d a.dck b.dck c.dck d.dck -D <deckdir> -f Commander -n 20 -s 42 -c 900 -q`
- `-c` is a wall-clock timeout per game that ends it as a **draw**; default 120 s. Always pass a generous value, or timeouts silently become draws.
- Startup (card DB load of ~34k cards) is ~5 s and ~1–2 GB heap. This is what the warm bridge pool saves.
- Forge ships 184 Commander precons as `.dck` in `forge-gui/res/quest/commanderprecons/`. Useful as a fixed benchmark pod.

## Timings (4 vCPU sandbox, 1 game at a time, default AI, no Monte Carlo)

Pod: Elven Empire [KHC], Arcane Wizardry [C17], Draconic Domination [C17], Death Toll [DSC]. Seed 42.

| Format | Games | Mean s/game | Max s/game | Mean Forge turns | Draws/timeouts | Crashes |
| --- | --- | --- | --- | --- | --- | --- |
| 1v1 (Elves vs Wizards) | 20 | **3.0** | 8.0 | 10.1 | 0 | 0 |
| 4-player | 20 | **29.4** | 61.4 | 27.3 | 0 | 0 |

Implications: a 1,000-game 4-player run is ~8.2 CPU-hours single-threaded, about 2 hours on a 4-core worker running 4 bridges in parallel (assumes roughly linear scaling, not yet measured). 1,000 1v1 games is ~50 CPU-minutes. Flat Monte Carlo AI (`-mc on`) will be slower; not timed yet.

4-player results were lopsided (Death Toll 11, Dragons 6, Elves 2, Wizards 1 of 20) and seat order did **not** rotate: `SimulateMatch` keeps the same seat order and lets Forge pick who starts. Our bridge must set seat order itself.

## Determinism

Same seed + same decks gave byte-identical logs for a 4-player game run twice in parallel (seed 7, 1,655 log lines). `MyRandom` is an `InheritableThreadLocal`, seeded via `MyRandom.setRandom(new Random(seed))`, so parallel games in one JVM don't share a stream.

Risk: `AiController` (~line 3382) and `AvailableActions` use **wall-clock deadlines** (`System.nanoTime()`) for some AI decisions. Under load a decision can time out differently and the game diverges. The bridge should make these deadlines very large (or patch them to count actions) for batch runs, and the Phase 1 determinism test should run under load.

## Classes to use

| Need | Class (package) | Notes |
| --- | --- | --- |
| Engine init | `forge.model.FModel.initialize(null, null)` (forge-gui) | Loads card DB, formats, AI profiles. Needs `res/`. The bridge depends on forge-gui, not only forge-game + forge-ai as the plan assumed. |
| Headless entry | `forge.view.Main` with arg `sim` -> `forge.view.SimulateMatch` (forge-gui-desktop) | Reference only. Our `GameRunner` replaces it. |
| Rules | `forge.game.GameRules(GameType.Commander)`, `setAppliedVariants(EnumSet.of(GameType.Commander))` | Holds poison threshold, mana burn, sim timeout. No life/commander-damage/mulligan fields. |
| Format enum | `forge.game.GameType.Commander` (wraps `forge.deck.DeckFormat.Commander`) | |
| Players | `forge.game.player.RegisteredPlayer.forCommander(deck)` then `setStartingLife(n)`, `setPlayer(lobbyPlayer)` | `forCommander` sets 40 life; override after. |
| AI player | `forge.player.GamePlayerUtil.createAiPlayer(name, avatar, profile)` -> `forge.ai.LobbyPlayerAi` -> `forge.ai.PlayerControllerAi` | Profiles in `res/ai/*.ai`: Default, Cautious, Reckless, Experimental, Hard, Hardest. |
| Match / game | `forge.game.Match(rules, players, title)`, `match.createGame()`, `game.setNoGUIUser()`, `match.startGame(game)` | `startGame` runs the whole game synchronously on the calling thread. |
| Seat order / first player | `Game` keeps players in `RegisteredPlayer` list order; starting player chosen in `GameAction.startGame` | Pass decks in seat order; check how to force the starting player (Phase 1). |
| Deck loading | `forge.deck.io.DeckSerializer.fromFile(File)` | `.dck` format: `[metadata] Name=…`, `[commander] 1 Name|SET`, `[main] 1 Name|SET`. Our parser emits this. |
| Event bus | `game.subscribeToEvents(obj)` (Guava `EventBus`, synchronous, game thread) | ~60 event records in `forge.game.event`, e.g. `GameEventTurnBegan(turnOwner, turnNumber)`, `GameEventTurnPhase`, `GameEventSpellAbilityCast`, `GameEventSpellResolved`, `GameEventCardChangeZone`, `GameEventAttackersDeclared`, `GameEventBlockersDeclared`, `GameEventPlayerDamaged(target, source, amount, combat, infect)`, `GameEventPlayerLivesChanged`, `GameEventLandPlayed`, `GameEventMulligan`, `GameEventGameOutcome`. Visitor interface `IGameEventVisitor`. |
| Game end | `game.setGameOver(GameEndReason)`, `game.getOutcome()` | `GameEndReason`: AllOpponentsLost, Draw, WinsGameSpellEffect, …. Per-player `GameLossReason`: Conceded, LifeReachedZero, Milled, Poisoned, SpellEffect, CommanderDamage. |
| State views | `forge.game.GameView`, `PlayerView`, `CardView` (trackable) | Built for network play; carry per-viewer visibility. Good base for the server-side hidden-info filter. |
| Text log | `game.getGameLog()` | Fallback only; we build structured events from the bus. |
| Mulligans | `forge.game.mulligan.MulliganService`, `LondonMulligan` | Called from `GameAction.startGame` (line ~2389). |
| RNG | `forge.util.MyRandom.setRandom(new Random(seed))` | Per thread. |

## Rules variants: what Forge can and can't express

| Setting | Status | How |
| --- | --- | --- |
| Starting life 20/30/40/custom | **Supported** | `RegisteredPlayer.setStartingLife(n)` |
| Commander damage 21 | Supported (default) | Hard-coded |
| Commander damage **Off / custom** | **Not expressible** | `Player` state-based check hard-codes `>= 21` (`Player.java` ~line 2132). Needs a small Forge patch (rules field). |
| London mulligan | Supported | Global `StaticData.instance().setMulliganRule(London)` (process-wide, not per game) |
| First mulligan free **on/off** | **Not expressible** | `MulliganService` hard-codes free = (players > 2 or Brawl). 4-player default (on) and 1v1 default (off) match the plan's defaults, but the user can't flip either. Needs a patch. |
| Turn cap (draw) | **Bridge** | No built-in turn limit. Subscribe to `GameEventTurnBegan` and call `game.setGameOver(GameEndReason.Draw)`. Forge's turn number counts every player's turn (a 4-player Forge "turn 25" is round 7). **Decided (John, 2026-11-23): the cap is per round.** The game ends as a draw when the starting player's 25th turn begins, so 24 full rounds are played. Don't derive this from Forge's turn number, since eliminated players shrink the rotation. The bridge counts rounds itself: on each `GameEventTurnBegan`, a new round starts when the active player's seat (counted from the starting player) is not after the previous active player's seat. This still works when the starting player has been eliminated. Draw when round 25 begins. |
| Banned list, colour identity | Backend (as planned) | Forge has `DeckFormat.Commander` legality and `res/formats/Casual/Commander.txt`; **no Duel Commander list** ships with Forge, so the backend must own it. |
| Win type | Partly | `LifeReachedZero` doesn't say combat vs non-combat. Infer from the last `GameEventPlayerDamaged.combat` before the loss. Combo/alt-win shows as `SpellEffect` / `WinsGameSpellEffect`. |

Recommendation: run a **pinned Forge fork** with a small patch adding `commanderDamageToLose` (0 = off) and `firstMulliganFree` (nullable override) to `GameRules`. About 20 lines; fits the GPL / open-source plan. Alternative without a fork is reflection or bytecode tricks, which I don't recommend.

## Differences from the plan

1. The bridge needs **forge-gui** too (FModel init, `GamePlayerUtil`, `res/`), not only forge-game and forge-ai.
2. `PlayerController` has **113 abstract methods**. Rather than writing `RemotePlayerController` from scratch, Phase 5 should reuse Forge's `PlayerControllerHuman` (forge-gui) and implement `forge.gui.interfaces.IGuiGame` (~340 lines) to turn its calls into our `prompt` messages. Forge's own network play does exactly this (`forge.gamemodes.net.ProtocolGuiGame`, `NetworkGuiGame`).
3. Two rules settings need a Forge patch (above).
4. `SimulateMatch` does not rotate seats; the bridge must.
5. AI decisions have wall-clock deadlines that threaten determinism under load.

## Open items for Phase 1
- Force the starting player from `seat_order`.
- Measure parallel scaling (N bridges on N cores) and memory per bridge.
- Time with `-mc on` (Monte Carlo) to size later phases.
- Turn cap is per round (see rules table). Report win turns per round too, not as Forge turn numbers.

## Phase 1 findings

- **Determinism bug in Forge's AI** (`forge/patches/0002-deterministic-forced-attackers.patch`): `AiAttackController` checked "must attack" creatures on a thread pool, so the order attackers were added (and so combat damage and trigger order) changed from run to run of the same seed. In the Phase 1 batch, 1 of 5 replayed games had a different log. The patch runs those checks in order on the game thread. The pool threads also weren't named `Game...` (see below), which is a second source of races.
- **Patch** (`forge/patches/0001-mtgsim-rules.patch`, ~50 lines): adds `GameRules.commanderDamageToLose` (0 = off, used by the state-based check and the AI's lethal-commander check in `ComputerUtilCombat`), `GameRules.firstMulliganFree` (null keeps Forge's rule) and `GameRules.startingPlayerIndex` (so the backend controls who goes first). Forge's `CommanderPlan` still weights commander damage against 21; harmless for the default, worth revisiting if custom thresholds get used a lot.
- **Installed poms say `${revision}`.** Forge uses CI-friendly versions without the flatten plugin, so nothing outside its own build can resolve `forge-*:2.0.17-SNAPSHOT`. `scripts/build-forge.sh` rewrites the installed poms.
- **Thread names matter.** `ThreadUtil.isGameThread()` is `Thread.currentThread().getName().startsWith("Game")`. On any other thread `GameAction.invoke` hands work to a pool asynchronously, which races (puzzle states were applied after the game had moved on). All bridge threads are named `Game mtgsim ...`.
- **AI decision timeout** is `Game.AI_TIMEOUT` (public field, seconds, default 5). The bridge sets 60 s so wall-clock deadlines don't change batch games under load.
- **Don't start Sentry.** `forge.view.Main` calls `Sentry.init` with Forge's DSN, which reports errors to Forge's server. The bridge never goes through `Main`; it calls `GuiBase.setInterface` + `FModel.initialize` itself.
- **Assets:** `GuiDesktop.getAssetsDir()` is hard-coded (`../forge-gui/` for git builds). The bridge subclasses it (`HeadlessGui`) and takes the folder from `-Dmtgsim.forge.assets`.
- **Blockers event quirk:** `GameEventBlockersDeclared` maps an unblocked attacker to itself. The logger drops those.
- **First turn:** `PhaseHandler.setupFirstTurn` fires `GameEventTurnBegan` for turn 1 *before* the start-game hook runs, so puzzle turn limits start counting after the hook.
- **Puzzles** use Forge's `GameState` text format with `p0..p3` keys, so 4-player puzzles work. The harness applies it through `Match.startGame(game, hook)`.
- **Win type** isn't in Forge's outcome: `LifeReachedZero` covers both combat and drain. The bridge records whether each player's last life loss was combat damage; the backend calls the win `combat` or `noncombat`. Combo detection proper waits for Commander Spellbook (Phase 4).
- **Who eliminated whom** is approximated by the controller of the last damage source to hit the player. Life loss without damage (drain) and poison aren't attributed yet.

## Phase 4 findings (deck-aware AI)

The plan assumed Forge's AI plays every deck the same way. The pinned Forge already reads decks:

- **`DeckPlan`** (`forge.ai.simulation`) classifies each deck as one of AGGRO, BURN, CONTROL, COMBO, RAMP, LANDS or MIDRANGE. The AI profile property `FLAT_MC_DECK_PLAN` is `auto` by default, or an archetype name to force it. `AiController.deckPlan(Player)` caches the result.
- **`CommanderPlan`** adds commander strategies (VOLTRON, TOKENS, ARISTOCRATS, SPELLSLINGER, COUNTERS, LANDFALL, GRAVEYARD, ARTIFACTS, TRIBAL, STAX) and known two-card combos from `res/ai/commander-bracket-combos.txt` and `ai-commander-combos.txt`.
- **`ComboPlan` / `ComboCatalog`** read `res/ai/ai-combos.txt`; **`AntiCombo`** aims removal at combos it can see on other boards.
- **Smart mulligans** (`OpeningHand`) are on: `FLAT_MC_MULLIGAN` defaults to true.
- **Threat choice**: `AiAttackController.choosePreferredDefenderPlayer` scores opponents by `evaluateBoardPosition` plus a low-life bonus. Commander damage is a TODO there.
- **Monte Carlo look-ahead was off in every run so far.** `Game.AI_FLAT_MONTE_CARLO` defaults to false and the bridge never set it. The `ai_flat_mc` rule (bridge) and `mtgsim benchmark --mc` turn it on; such runs get `+mc` on their `ai_version`.
- The bridge now logs a `deck_plan` event per seat right after `game_start` (archetype, strategies, combos). It only reads the cached plan, so games are unchanged: seed 7, 4 games gave identical results before and after, with 4 more events each.
- In the benchmark pod Forge sees elves and deathtoll as RAMP and dragons and wizards as AGGRO. No control or combo deck is in the pod, so per-archetype numbers cover only those two.
- **Look-ahead measured** (`data/benchmarks/`, 200 games each, seed 20261124, 4 games in parallel): blunders 20.2 → 19.4 per 100 turns (missed lethal 0.89 → 0.77, unused mana 13.9 → 13.4, bad attacks 5.4 → 5.3), mean game 41 s → 97 s, longest 163 s → 352 s. A 4-game sample had suggested a halving; it was noise. See KI-21.
- `Game.AI_FLAT_MONTE_CARLO` is a field on the game, so it can't be set for some seats only. Measuring whether look-ahead wins more needs a per-player switch (a Forge patch or an AI-profile property).
- **Forcing a deck type per deck** (`forge/patches/0003-derived-ai-profiles.patch`): AI settings live in profiles shared by name, so one player can't get a different `FLAT_MC_DECK_PLAN` without a profile of its own. The patch adds `AiProfileUtil.registerDerivedProfile(name, base, changes)`; the bridge registers `<profile>+plan=<type>` for a deck whose owner set a type and logs `"forced": true` on its `deck_plan` event. The type drives smart mulligans (`OpeningHand`, on by default), ramp payoffs (`GuardedAbilities`) and the look-ahead's plan. Games without a forced type are unchanged (the first 4 benchmark games replayed identically).
- **Deck themes** (`forge/patches/0004-forced-commander-strategies.patch`): the AI profile property `FLAT_MC_COMMANDER_STRATEGIES` (`auto` by default, or up to two strategy names) replaces what `CommanderPlan.scan` found. The bridge registers `<profile>+themes=<LIST>` for a deck with themes Forge knows (reanimator is Forge's GRAVEYARD; storm, discard and lifegain have no Forge strategy) and logs `"themes_forced": true`. Commander strategies only change play through `StrategicEvaluator`, i.e. with look-ahead on. `DeckPlan.forSetting` caches plans in a static map keyed by the deck, so the patch adds the strategies setting to that key; without it a second game with the same deck got the first game's strategies.
- **Per-card AI settings work with look-ahead off.** Forge's card scripts carry SVars the plain AI reads: `AIPriorityModifier` (added to the spell order in `ComputerUtilAbility`), `PlayMain1=ALWAYS`, `AIEvaluationModifier` (added to `CreatureEvaluator`'s value), `DoNotDiscardIfAble` and `SacMe`. The bridge (`DeckHints`) sets them for card tags and raises the priority of cards whose rules text fits a theme.
- **A zone change drops runtime SVars.** Forge builds a fresh `Card` from the paper card whenever a card changes zone (`CardCopyService.copyCard` → `getCard`), so SVars set at game start are gone once the card is drawn. The bridge sets them again on every `GameEventCardChangeZone` (finding the card with `game.findById`), and marks a card `MtgsimHinted` so it does it once per zone. `GameEventGameStarted` fires before mulligans, so the opening hand already has them. Games without hints are unchanged (the first 4 benchmark games replayed identically).
- **Threat scoring** (`forge/patches/0005-threat-scoring.patch`). Forge chose whom to attack (`AiAttackController.choosePreferredDefenderPlayer`) by `evaluateBoardPosition` plus a low-life bonus, with commander damage a TODO; removal added a quarter of the target controller's `evaluateBoardPosition`; counterspells ignored who cast the spell; and `DestroyAllAi` judged a board wipe against the first opponent in turn order that had something to hit. The patch adds `forge.ai.ThreatScore`: board (power, permanents, lands, loyalty), hand size, life, combo pieces in play (`AntiCombo.weight`) and commander damage dealt, all public information, cached through `AiCache`. With the profile property `THREAT_SCORING` on (the bridge sets it through a derived `+threat=true` profile unless the rule `ai_threat_scoring` is false): removal adds half the controller's threat; in multiplayer a spell of the top threat (mana value 2 or more) is always worth a counter, while a cheap spell (3 or less) of an opponent under half the top threat, not aimed at the AI, is not; board wipes are judged against opponents in threat order; attacks keep Forge's choice of player and add commander damage dealt and "the AI's creatures have the power to kill this player now"; after the attack is chosen, an attacker none of the top threat's untapped creatures can block goes at the top threat (not a commander, not out of an attack that kills its player). The bridge logs every player's score on `turn_start` (`threats`).
- **Attacking the leader backfires.** Choosing the attacked player by threat score (benchmark runs 1 and 2) raised bad attacks from 5.4 to 6.2 and 7.4 per 100 turns: the leader has the biggest blockers. Forge's own score already counts how much each opponent can hit the AI for next turn (`predictNextCombatsRemainingLife`), which matters for whom to attack; that term is also slow, so the threat score leaves it out. Final run (`data/benchmarks/forge-default-4.json`): blunders 20.2 → 20.5 per 100 turns (within noise), missed lethal 0.89 → 0.56, mean game 41 s → 36 s.
- **Crack-back** (`forge/patches/0006-crack-back.patch`, off by default). Forge already keeps blockers home (`AiAttackController.notNeededAsBlockers`, using `ComputerUtil.predictNextCombatsRemainingLife`), but it judges each opponent's next attack on its own and takes the worst, while every opponent gets a turn before the AI's next one. With the profile property `CRACK_BACK` (rule `ai_crack_back`) the damage is added up, in full for an opponent likely to attack the AI (no other opponent of theirs has both a higher threat score and no more life) and half otherwise. Benchmark (`data/benchmarks/forge-default-4+crackback.json`): blunders 20.5 → 22.2 per 100 turns, bad attacks 5.5 → 6.5, attackers per turn 0.93 → 0.90; all within the bootstrap 95% range, no gain, so it stays off.
- **Look-ahead on one seat.** `AiController.setFlatMonteCarloOverride` switches Forge's look-ahead per player; the bridge rule `ai_flat_mc_slots` uses it and `mtgsim benchmark --mc-one-seat` gives it to one deck per game in turn. Result (`data/benchmarks/forge-default-4+mc1.json`, 200 games, 50 with look-ahead per deck): decks won 22.0% of games with it (95% range 17–28%) and 25.8% without (22–29%); no deck did clearly better with it. Look-ahead doesn't make the AI win more against the plain AI, and games take 40% longer.

- **Commander mulligans** (`forge/patches/0007-commander-mulligans.patch`, on by default: rule `ai_commander_mulligan`). Forge's smart mulligan (`OpeningHand`, on through `FLAT_MC_MULLIGAN`) judges a hand by the deck's archetype, and `CommanderPlan.archetypeHint` makes every tribal commander deck AGGRO, so the wizards and dragons precons wanted three plays of mana value 3 or less by turn three from 99 singleton cards. Dragons mulliganed 0.88 times a game and went to five cards in 10% of games. With the profile property `COMMANDER_MULLIGAN`, a player with a commander keeps by `OpeningHand.CommanderHand`: no lands, or all but one card lands, is a mulligan; seven or six cards keep with 3 to 5 lands and a plan (a castable play of mana value 3 or less, or a commander of 4 or less in the hand's colours), or 2 lands with a castable mana rock, dork or land search, or two cheap plays; five cards keep with 2 lands or 1 land and ramp; four are always kept. Benchmark (`data/benchmarks/forge-default-5.json`, 200 games): mulligans per game dragons 0.88 → 0.56, wizards 0.64 → 0.52, elves 0.30 → 0.38, Death Toll unchanged; blunders 17.8 → 17.6 per 100 turns (re-scored baseline); wizards won 12% of games against 9%, within noise.
- **Spell timing** (`forge/patches/0008-spell-timing.patch`, off by default: rule `ai_spell_timing`). Forge casts instant-speed removal on its own turn as soon as it likes a target, often in combat, and keeps creatures for main phase 2, so the wizards deck spent its mana on removal and then could not cast its creature (puzzle `hold-up-03`). With the profile property `SPELL_TIMING`, `forge.ai.SpellTiming` holds instant removal, bounce, burn, edicts and instant card draw on the AI's own turn (before its end step, with an empty stack) while a sorcery-speed spell of the hand or command zone is affordable, and puts them after sorcery-speed spells in the play order; with a counterspell in hand it also skips a sorcery-speed spell that would tap it below the counterspell (except its commander and ramp). Forge also kept lands reserved for a main phase 2 spell (`HELD_MANA_SOURCES_FOR_MAIN2`) through the opponents' turns when that spell was never cast; the reservation now ends with the AI's turn when the property is on. Benchmark (`data/benchmarks/forge-default-5+timing.json`, with the Commander mulligans): wizards cast 121 instants on opponents' turns against 43 before, but won 7.5% of games against 12% with the mulligans alone; Death Toll 27% → 20.5%; bad attacks 5.5 → 6.0; blunders 17.6 → 18.2. No gain, so it stays off. `hold-up-02` still fails for another reason (KI-2).
- **Unused mana held up for interaction** is no longer a blunder (`app/stats/blunders.py`): the check sets aside the cost of the dearest instant or flash card the player could cast. Old benchmarks are re-scored with `data/benchmarks/forge-default-4-rescored.json` (same 200 games: 20.5 → 17.8 blunders per 100 turns, unused mana 14.5 → 11.8). Games took 30 s on average in both new runs against 36 s for the re-scored baseline's games; the baseline ran on another day, so part of that may be the machine.
- **Look-ahead for a pod** (`forge/patches/0009-pod-lookahead.patch`, on by default: rule `ai_pod_lookahead`). Forge's look-ahead scores a position with `GameStateEvaluator`, which averages the opponents' life but adds up every opponent's permanents and cards in hand. With three opponents their boards outweigh the AI's own, so a 1-for-1 removal spell on one opponent scored as high as a creature of the AI's own, and the rollouts preferred trading to building. With the profile property `POD_LOOKAHEAD` the opponents' boards and hands count as their average, like their life. The same property stops `CommanderPlan.archetypeHint` from making tribal decks AGGRO (KI-27): wizards and dragons are now read as midrange, which changes the look-ahead's plan terms and the cards a mulligan bottoms. One-seat benchmark (`data/benchmarks/forge-default-6+mc1.json`, 200 games): the look-ahead seat won 28.5% of its games (95% range 23–35%) against 23.5% (20–27%) for the others; before, 22.0% against 25.8%. Games took 40 s on average, against 51 s. A control run on the same day with the rule off (`data/benchmarks/forge-default-6+mc1-podoff.json`) gave 27.5% (22–34%) against 24.2%, at 37 s a game: most of the gain since the first one-seat test comes from the newer AI around the look-ahead (Commander mulligans), not from this patch, which adds about a point, within noise. It stays on because it is neutral and it fixes the arithmetic for a pod.
