package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.io.File;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.node.ObjectNode;

import forge.ai.ComputerUtilAbility;
import forge.deck.Deck;
import forge.deck.DeckSection;
import forge.deck.io.DeckSerializer;
import forge.item.PaperCard;
import forge.game.Game;
import forge.game.GameEndReason;
import forge.game.GameRules;
import forge.game.GameState;
import forge.game.GameType;
import forge.game.Match;
import forge.game.card.Card;
import forge.game.event.GameEventCardStatsChanged;
import forge.game.event.GameEventPlayerPriority;
import forge.game.event.GameEventTurnPhase;
import forge.game.phase.PhaseType;
import forge.game.player.Player;
import forge.game.player.PlayerView;
import forge.game.player.RegisteredPlayer;
import forge.game.replacement.ReplacementHandler;
import forge.game.spellability.Spell;
import forge.game.zone.ZoneType;
import forge.player.GamePlayerUtil;
import forge.trackable.Tracker;

/**
 * The speed changes: CPU-time game limits, and Forge's performance mode (tap and untap replacements looked for only
 * on the battlefield and in the command zone) giving the same answers as the full scan. Needs MTGSIM_FORGE_ASSETS.
 */
class SpeedChangesTest {
    private static String assets;

    @BeforeAll
    static void init() {
        assets = System.getProperty("mtgsim.forge.assets");
        if (assets == null || assets.isEmpty() || assets.startsWith("${")) {
            assets = null;
            return;
        }
        System.setProperty("java.awt.headless", "true");
        BridgeMain.initForge(assets);
    }

    /** EngineTest's duel, with this class's assets (EngineTest's are only set once its own tests start). */
    static GameRunner.Request duel(long seed) {
        GameRunner.Request r = new GameRunner.Request();
        r.gameId = "speed-" + seed;
        r.decks.add(precon("Elven Empire [KHC] [2021].dck"));
        r.decks.add(precon("Arcane Wizardry [C17] [2017].dck"));
        r.seatOrder = List.of(0, 1);
        r.seed = seed;
        return r;
    }

    static DeckSpec precon(String fileName) {
        Deck d = DeckSerializer.fromFile(new File(assets, "res/quest/commanderprecons/" + fileName));
        DeckSpec spec = new DeckSpec();
        spec.name = d.getName();
        for (Map.Entry<PaperCard, Integer> e : d.get(DeckSection.Commander)) {
            spec.commanders.add(e.getKey().getName());
        }
        for (Map.Entry<PaperCard, Integer> e : d.getMain()) {
            spec.cards.add(new DeckSpec.Entry(e.getKey().getName(), e.getValue()));
        }
        return spec;
    }

    @Test
    void cpuClockCountsWork() {
        // Only that work counts: the clock is the whole process's CPU time, so just after start-up the JIT and
        // the garbage collector add to it too (CI saw 540 ms during a 500 ms sleep). That waiting doesn't count
        // is checked end to end by idleWaitUnderTheBackstopIsNotStopped.
        assumeTrue(CpuClock.measuresCpu(), "no process CPU time on this JVM");
        long cpu0 = CpuClock.nanos();
        long end = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(500);
        long x = 0;
        while (System.nanoTime() < end) {
            x += System.nanoTime() % 7;
        }
        long spun = CpuClock.nanos() - cpu0;
        assertTrue(x >= 0);
        assertTrue(spun > TimeUnit.MILLISECONDS.toNanos(300), "spinning 500 ms used only " + spun / 1_000_000 + " ms");
    }

    @Test
    void idleWaitUnderTheBackstopIsNotStopped() throws Exception {
        assumeTrue(assets != null && CpuClock.measuresCpu(), "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request req = duel(7);
        req.rules.maxActionSeconds = 2;
        // a 4 s wait uses no CPU: before, the 2 s wall-clock limit stopped the game here; now only the CPU
        // limit (2 s) or the wall-clock backstop (3 x 2 s) can
        ObjectNode r = new GameRunner().run(req, e -> {
            if (e.get("type").asText().equals("turn_start") && e.get("turn").asInt() == 2) {
                try {
                    Thread.sleep(4_000);
                } catch (InterruptedException ex) {
                    Thread.currentThread().interrupt();
                }
            }
        });
        // only the slept turn matters: on a slow runner a later decision can really use 2 s of CPU (KI-F29)
        boolean stoppedAtTheWait = r.get("end_reason").asText().equals("timeout") && r.get("rounds").asInt() <= 2;
        assertFalse(stoppedAtTheWait, r.toString());
    }

    @Test
    void busyGameWithoutActionsIsStoppedByCpuTime() throws Exception {
        assumeTrue(assets != null && CpuClock.measuresCpu(), "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request req = duel(7);
        req.rules.maxActionSeconds = 2;
        ObjectNode r = new GameRunner().run(req, e -> {
            if (e.get("type").asText().equals("turn_start") && e.get("turn").asInt() == 2) {
                long end = System.nanoTime() + TimeUnit.SECONDS.toNanos(30);
                long x = 0;
                while (System.nanoTime() < end && !Thread.currentThread().isInterrupted()) {
                    x += System.nanoTime() % 7; // a stuck AI: busy, no progress
                }
                assertTrue(x >= 0);
            }
        });
        assertEquals("timeout", r.get("end_reason").asText());
        assertTrue(r.get("error").asText().contains("no game action for 2 s of CPU time in round 2"), r.toString());
    }

    @Test
    void longTurnThatKeepsMovingIsNotStopped() throws Exception {
        assumeTrue(assets != null && CpuClock.measuresCpu(), "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request req = duel(7);
        req.rules.maxActionSeconds = 3;
        req.rules.turnCap = 8;
        // each action takes 0.8 s, so one turn takes far longer than the limit but never stands still for it
        java.util.Set<String> actions = java.util.Set.of("draw", "zone_change", "land_played", "spell_cast", "resolve");
        long limit = TimeUnit.SECONDS.toNanos(req.rules.maxActionSeconds);
        long[] turn = new long[1]; // time spent in the current turn
        long[] longest = new long[1];
        ObjectNode r = new GameRunner().run(req, e -> {
            if (e.get("type").asText().equals("turn_start")) {
                turn[0] = 0;
            } else if (actions.contains(e.get("type").asText()) && longest[0] < 2 * limit) {
                long start = System.nanoTime();
                while (System.nanoTime() - start < TimeUnit.MILLISECONDS.toNanos(800)) {
                    Thread.onSpinWait();
                }
                turn[0] += System.nanoTime() - start;
                longest[0] = Math.max(longest[0], turn[0]);
            }
        });
        assertTrue(longest[0] > limit, "no turn had enough actions to pass the limit: " + longest[0]);
        assertEquals("turn_cap", r.get("end_reason").asText(), r.toString());
    }

    @Test
    void onlyEventsThatMoveTheGameCountAsActions() {
        EventLogger logger = new EventLogger(null, new RulesConfig(), Map.of(0, 0, 1, 1), e -> { });
        PlayerView a = new PlayerView(0, new Tracker());
        PlayerView b = new PlayerView(1, new Tracker());
        assertTrue(logger.isAction(new GameEventTurnPhase(a, PhaseType.MAIN1, "")));
        assertTrue(logger.isAction(new GameEventPlayerPriority(a, PhaseType.MAIN1, a)));
        // an AI that keeps picking a spell it can't pay for gets priority back each time: going nowhere
        assertFalse(logger.isAction(new GameEventPlayerPriority(a, PhaseType.MAIN1, a)));
        assertFalse(logger.isAction(new GameEventCardStatsChanged(List.of())));
        // passing to the next player moves the game on
        assertTrue(logger.isAction(new GameEventPlayerPriority(a, PhaseType.MAIN1, b)));
        assertTrue(logger.isAction(new GameEventPlayerPriority(a, PhaseType.MAIN1, a)));
    }

    /** Whether each named card on p0's battlefield could untap in p0's untap step and could be tapped. */
    static Map<String, String> tapAnswers(boolean inPlayOnly) throws Exception {
        boolean before = ReplacementHandler.tapScansInPlayOnly();
        ReplacementHandler.setTapScansInPlayOnly(inPlayOnly);
        try {
            GameRules rules = new GameRules(GameType.Puzzle);
            rules.setAppliedVariants(EnumSet.of(GameType.Puzzle));
            rules.setGamesPerMatch(1);
            List<RegisteredPlayer> players = new ArrayList<>();
            for (int seat = 0; seat < 2; seat++) {
                RegisteredPlayer rp = new RegisteredPlayer(new Deck());
                rp.setStartingHand(0);
                rp.setPlayer(GamePlayerUtil.createAiPlayer("P" + seat, seat, ""));
                players.add(rp);
            }
            Match match = new Match(rules, players, "tap-scan");
            Game game = match.createGame();
            game.setNoGUIUser();
            GameState state = new GameState();
            // Colossus of Sardia: doesn't untap (from any zone, no ActiveZones); Choke: Islands don't untap
            // (battlefield). Copies in hand, library and graveyard must change nothing.
            state.parse(List.of("activeplayer=p1", "activephase=MAIN1", "p0life=40", "p1life=40",
                    "p0battlefield=Colossus of Sardia|Tapped;Island|Tapped;Grizzly Bears|Tapped;Forest;Mind Stone",
                    "p0hand=Choke;Colossus of Sardia", "p0graveyard=Choke", "p0library=Colossus of Sardia;Forest",
                    "p1battlefield=Choke;Forest", "p1library=Forest;Forest"));
            Map<String, String> answers = new LinkedHashMap<>();
            Thread t = new Thread(() -> match.startGame(game, () -> {
                state.applyToGame(game);
                Player p0 = game.getPlayers().get(0);
                for (Card c : p0.getCardsIn(ZoneType.Battlefield)) {
                    answers.put(c.getName(), "untap=" + c.canUntap(p0, true) + " tap=" + c.canTap());
                }
                game.setGameOver(GameEndReason.Draw);
            }), "Game mtgsim tap-scan test");
            t.setDaemon(true);
            t.start();
            t.join(TimeUnit.SECONDS.toMillis(60));
            return answers;
        } finally {
            ReplacementHandler.setTapScansInPlayOnly(before);
        }
    }

    @Test
    void performanceModeScansGiveTheSameAnswers() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        assertTrue(ReplacementHandler.tapScansInPlayOnly(), "the bridge limits tap/untap scans to play");
        // Forge's performance mode also changes how spells cast from another player's zones are checked: kept off
        assertFalse(Spell.isPerformanceMode(), "the bridge leaves Forge's performance mode off");
        Map<String, String> fast = tapAnswers(true);
        Map<String, String> full = tapAnswers(false);
        assertEquals(full, fast);
        assertEquals("untap=false tap=false", fast.get("Colossus of Sardia"));
        assertEquals("untap=false tap=false", fast.get("Island"));
        assertEquals("untap=true tap=false", fast.get("Grizzly Bears"));
        assertEquals("untap=true tap=true", fast.get("Forest"));
    }

    /** Scute Swarms on p0's battlefield at the end of a puzzle where p0 has n of them and plays its seventh land. */
    static long scutesAfterLandfall(int n, int batch) throws Exception {
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "scute-" + n + "-" + batch;
        req.players = 4;
        req.rules.aiTriggerBatch = batch;
        String scutes = String.join(";", java.util.Collections.nCopies(n, "Scute Swarm"));
        req.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40", "p2life=40", "p3life=40",
                "p0battlefield=" + scutes + ";Forest;Forest;Forest;Forest;Forest;Forest", "p0hand=Forest",
                "p0library=Forest;Forest;Forest", "p1library=Mountain;Mountain;Mountain", "p2library=Forest;Forest", "p3library=Forest;Forest");
        List<ObjectNode> events = new ArrayList<>();
        new PuzzleRunner().run(req, events::add);
        long in = events.stream().filter(e -> e.path("type").asText().equals("zone_change")
                && e.path("card").path("card").asText().equals("Scute Swarm")
                && e.path("to").asText().equals("Battlefield") && e.path("seat").asInt() == 0).count();
        long out = events.stream().filter(e -> e.path("type").asText().equals("zone_change")
                && e.path("card").path("card").asText().equals("Scute Swarm")
                && e.path("from").asText().equals("Battlefield")).count();
        return in - out;
    }

    @Test
    void identicalTriggersBatchToTheSameBoard() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // 24 landfall triggers: each makes a copy, so the board doubles whether or not they are batched
        assertEquals(48, scutesAfterLandfall(24, 8));
        assertEquals(48, scutesAfterLandfall(24, 0));
        assertEquals(4, new RulesConfig().aiTriggerBatch);
    }

    /** For each card in a puzzle board: whether p0's ability list skips it, and how many abilities it really offers p0. */
    static Map<String, String> skipAnswers() throws Exception {
        GameRules rules = new GameRules(GameType.Puzzle);
        rules.setAppliedVariants(EnumSet.of(GameType.Puzzle));
        rules.setGamesPerMatch(1);
        List<RegisteredPlayer> players = new ArrayList<>();
        for (int seat = 0; seat < 2; seat++) {
            RegisteredPlayer rp = new RegisteredPlayer(new Deck());
            rp.setStartingHand(0);
            rp.setPlayer(GamePlayerUtil.createAiPlayer("P" + seat, seat, ""));
            players.add(rp);
        }
        Match match = new Match(rules, players, "skip-check");
        Game game = match.createGame();
        game.setNoGUIUser();
        GameState state = new GameState();
        state.parse(List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40",
                "p0battlefield=Forest;Forest;Forest;Mountain;Mountain;Mountain", "p0hand=Lightning Bolt",
                "p0graveyard=Think Twice",
                "p1battlefield=Forest;Grizzly Bears;Mind Stone;Lethal Vapors",
                "p1hand=Valakut Awakening;Bonecrusher Giant", "p1graveyard=Think Twice;Lightning Bolt",
                "p1exile=Lightning Bolt", "p1library=Forest;Forest"));
        Map<String, String> answers = new LinkedHashMap<>();
        Thread t = new Thread(() -> match.startGame(game, () -> {
            state.applyToGame(game);
            Player p0 = game.getPlayers().get(0);
            for (Card c : game.getCardsInGame()) {
                answers.put(c.getOwner().getName() + " " + c.getZone().getZoneType() + " " + c.getName(),
                        "skip=" + ComputerUtilAbility.offersNothingTo(c, p0)
                                + " offers=" + c.getAllPossibleAbilities(p0, false, null).size());
            }
            game.setGameOver(GameEndReason.Draw);
        }), "Game mtgsim skip test");
        t.setDaemon(true);
        t.start();
        t.join(TimeUnit.SECONDS.toMillis(60));
        return answers;
    }

    @Test
    void skippedCardsOfferNothing() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        Map<String, String> answers = skipAnswers();
        assertFalse(answers.isEmpty());
        for (Map.Entry<String, String> e : answers.entrySet()) {
            if (e.getValue().startsWith("skip=true")) {
                assertEquals("skip=true offers=0", e.getValue(), e.getKey());
            }
        }
        // the other player's ordinary cards are skipped, wherever they are
        assertEquals("skip=true offers=0", answers.get("P1 Battlefield Forest"));
        assertEquals("skip=true offers=0", answers.get("P1 Battlefield Grizzly Bears"));
        assertEquals("skip=true offers=0", answers.get("P1 Hand Bonecrusher Giant"));
        assertEquals("skip=true offers=0", answers.get("P1 Hand Valakut Awakening"));
        assertEquals("skip=true offers=0", answers.get("P1 Graveyard Think Twice"));
        assertEquals("skip=true offers=0", answers.get("P1 Exile Lightning Bolt"));
        // any player may activate Lethal Vapors, and p0's own cards are always checked
        assertEquals("skip=false offers=1", answers.get("P1 Battlefield Lethal Vapors"));
        assertTrue(answers.get("P0 Hand Lightning Bolt").startsWith("skip=false offers="));
        assertTrue(answers.get("P0 Graveyard Think Twice").startsWith("skip=false offers="));
    }

    @Test
    void skippingCardsLeavesGamesUnchanged() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        boolean before = ComputerUtilAbility.verifySkips;
        long skipped = ComputerUtilAbility.skippedCards;
        long mismatches = ComputerUtilAbility.skipMismatches;
        ComputerUtilAbility.verifySkips = true;
        try {
            GameRunner.Request req = duel(11);
            req.rules.turnCap = 6;
            List<ObjectNode> events = new ArrayList<>();
            new GameRunner().run(req, events::add);
            assertFalse(events.isEmpty());
        } finally {
            ComputerUtilAbility.verifySkips = before;
        }
        assertTrue(ComputerUtilAbility.skippedCards > skipped, "some cards were skipped");
        assertEquals(mismatches, ComputerUtilAbility.skipMismatches, "every skipped card really offered nothing");
    }
}
