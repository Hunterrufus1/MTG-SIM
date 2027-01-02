package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

import forge.ai.AiProps;
import forge.ai.WinThreat;
import forge.deck.Deck;
import forge.game.Game;
import forge.game.GameRules;
import forge.game.GameType;
import forge.game.Match;
import forge.game.card.Card;
import forge.game.card.CounterType;
import forge.game.player.Player;
import forge.game.player.RegisteredPlayer;
import forge.game.trigger.TriggerHandler;
import forge.game.zone.ZoneType;
import forge.item.PaperCard;
import forge.model.FModel;
import forge.player.GamePlayerUtil;

/**
 * Cards that win the game by themselves: they win no earlier than their text says, and opponents answer them by how
 * close they are (Forge patch 0043, rule ai_alt_wins). Needs Forge's assets (skipped otherwise).
 */
class AltWinTest {
    private static boolean ready;

    @BeforeAll
    static void init() {
        String assets = System.getProperty("mtgsim.forge.assets");
        ready = assets != null && !assets.isEmpty() && !assets.startsWith("${");
        if (ready) {
            System.setProperty("java.awt.headless", "true");
            BridgeMain.initForge(assets);
        }
    }

    private static final String LIBRARIES = "p0library=Swamp;Swamp;Swamp;Swamp|p1library=Plains;Plains;Plains;Plains";

    /** Plays a state (lines split by "|") and returns the result; the events go to the list. */
    private static JsonNode play(boolean on, int players, int turns, List<ObjectNode> events, String state)
            throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "altwin";
        req.players = players;
        req.turns = turns;
        req.rules.aiAltWins = on;
        req.state = List.of(state.split("\\|"));
        return new PuzzleRunner().run(req, events::add);
    }

    private static JsonNode play(boolean on, int players, int turns, String state) throws Exception {
        return play(on, players, turns, new ArrayList<>(), state);
    }

    private static boolean won(JsonNode result, int seat) {
        return result.path("players").path(seat).path("won").asBoolean();
    }

    private static boolean in(JsonNode result, int seat, String zone, String card) {
        for (JsonNode n : result.path("players").path(seat).path("zones").path(zone)) {
            if (n.asText().equals(card)) {
                return true;
            }
        }
        return false;
    }

    // --- the rules: no win before the card's condition and timing are met ---

    @Test
    void testOfEnduranceWaitsForItsControllersNextUpkeep() throws Exception {
        String state = "activeplayer=p1|activephase=MAIN1|p0life=40|p1life=%d|p1hand=Test of Endurance"
                + "|p1battlefield=Plains;Plains;Plains;Plains|" + LIBRARIES;
        JsonNode sameTurn = play(true, 2, 0, String.format(state, 60));
        assertTrue(in(sameTurn, 1, "battlefield", "Test of Endurance"));
        assertFalse(won(sameTurn, 1), "won the turn it was cast");
        assertFalse(won(play(true, 2, 1, String.format(state, 60)), 1), "won in the opponent's turn");
        assertTrue(won(play(true, 2, 2, String.format(state, 60)), 1), "50 or more life in its upkeep wins");
        assertFalse(won(play(true, 2, 2, String.format(state, 49)), 1), "49 life is not enough");
    }

    @Test
    void peaceInOurTimeNeedsTwelveCounters() throws Exception {
        // "|" separates card attributes too, so these lines are given apart
        for (int counters : new int[] {11, 12}) {
            assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
            PuzzleRunner.Request req = new PuzzleRunner.Request();
            req.players = 2;
            req.turns = 1;
            req.state = List.of("activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                    "p1battlefield=Peace in Our Time|Counters:PEACE=" + counters + ";Plains",
                    "p0library=Swamp;Swamp;Swamp", "p1library=Plains;Plains;Plains");
            assertEquals(counters == 12, won(new PuzzleRunner().run(req, e -> { }), 1), counters + " counters");
        }
    }

    /** How many turns pass before Peace in Our Time, just cast in a four-player game, wins; 0 if it hasn't in 24. */
    private static int turnsUntilPeaceWins(boolean on) throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.players = 4;
        req.turns = 24;
        req.rules.aiAltWins = on;
        String cards = String.join(";", java.util.Collections.nCopies(30, "Swamp"));
        req.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40", "p2life=40", "p3life=40",
                "p0battlefield=Peace in Our Time", "p0library=" + cards, "p1library=" + cards, "p2library=" + cards,
                "p3library=" + cards);
        List<ObjectNode> events = new ArrayList<>();
        JsonNode r = new PuzzleRunner().run(req, events::add);
        return won(r, 0) ? (int) events.stream().filter(e -> e.path("type").asText().equals("turn_start")).count() : 0;
    }

    @Test
    void peaceInOurTimeIsNotHurriedAlongByItsOpponents() throws Exception {
        assertEquals(17, turnsUntilPeaceWins(false), "before: its controller's fifth turn");
        int after = turnsUntilPeaceWins(true);
        assertTrue(after == 0 || after > 20, "won after " + after + " turns");
    }

    @Test
    void approachWinsOnlyOnTheSecondCast() throws Exception {
        String lands = "Plains;Plains;Plains;Plains;Plains;Plains;Plains";
        String state = "activeplayer=p1|activephase=MAIN1|p0life=40|p1life=40|p1hand=%s|p1battlefield=%s|" + LIBRARIES;
        JsonNode once = play(true, 2, 0, String.format(state, "Approach of the Second Sun", lands));
        assertFalse(won(once, 1), "the first cast won");
        assertEquals(47, once.path("players").path(1).path("life").asInt());
        String two = "Approach of the Second Sun;Approach of the Second Sun";
        assertTrue(won(play(true, 2, 0, String.format(state, two, lands + ";" + lands)), 1), "the second cast wins");
    }

    // --- the opponents answer it ---

    private static String mortify(String theirs, int life) {
        return "activeplayer=p0|activephase=MAIN1|p0life=40|p0hand=Mortify|p0battlefield=Swamp;Swamp;Plains|p1life=" + life
                + "|p1battlefield=" + theirs + "|" + LIBRARIES;
    }

    @Test
    void removalTakesTheCardThatIsAboutToWin() throws Exception {
        String state = mortify("Test of Endurance;Baneslayer Angel;Plains", 52);
        assertTrue(in(play(false, 2, 1, state), 1, "graveyard", "Baneslayer Angel"), "before: the creature");
        assertTrue(in(play(true, 2, 1, state), 1, "graveyard", "Test of Endurance"));
    }

    @Test
    void removalLeavesAWinThatIsFarOff() throws Exception {
        assertTrue(in(play(true, 2, 1, mortify("Test of Endurance;Baneslayer Angel;Plains", 12)), 1, "graveyard",
                "Baneslayer Angel"));
    }

    @Test
    void removalTakesTheCreatureThatIsAboutToWin() throws Exception {
        String state = mortify("Felidar Sovereign;Baneslayer Angel;Plains", 40);
        assertTrue(in(play(true, 2, 1, state), 1, "graveyard", "Felidar Sovereign"));
        String early = mortify("Felidar Sovereign;Baneslayer Angel;Plains", 10);
        assertTrue(in(play(true, 2, 1, early), 1, "graveyard", "Baneslayer Angel"));
    }

    @Test
    void aWipeIsCastToStopAWin() throws Exception {
        String state = "activeplayer=p0|activephase=MAIN1|p0life=40|p0hand=Tranquility|p0battlefield=Forest;Forest;Forest;"
                + "Doubling Season;Parallel Lives|p1life=55|p1battlefield=Test of Endurance;Plains|" + LIBRARIES;
        assertFalse(in(play(false, 2, 0, state), 1, "graveyard", "Test of Endurance"), "before: its own board mattered more");
        assertTrue(in(play(true, 2, 0, state), 1, "graveyard", "Test of Endurance"));
    }

    @Test
    void aCheapSpellThatWinsIsCountered() throws Exception {
        // a player far behind casts a two-mana card: normally left for the others
        String state = "activeplayer=p1|activephase=MAIN1|p0life=40|p0hand=Counterspell|p0battlefield=Island;Island"
                + "|p0library=Island;Island;Island|p1life=5|p1hand=Thassa's Oracle|p1battlefield=Island;Island"
                + "|p2life=40|p2battlefield=Baneslayer Angel;Serra Angel;Shivan Dragon;Plains;Plains|p2library=Plains;Plains;Plains"
                + "|p3life=40|p3library=Plains;Plains;Plains";
        assertTrue(won(play(false, 4, 0, state), 1), "before: it was let through");
        assertFalse(won(play(true, 4, 0, state), 1));
    }

    @Test
    void attacksGoAtThePlayerAboutToWin() throws Exception {
        String state = "activeplayer=p0|activephase=MAIN1|p0life=40|p0battlefield=Serra Angel;Serra Angel;Swamp"
                + "|p0library=Swamp;Swamp;Swamp|p1life=52|p1battlefield=Test of Endurance;Plains|p1library=Plains;Plains;Plains"
                + "|p2life=40|p2battlefield=Craw Wurm;Craw Wurm;Forest|p2library=Forest;Forest;Forest";
        assertTrue(play(true, 3, 0, state).path("players").path(1).path("life").asInt() < 50, "not brought below 50");
    }

    @Test
    void removalTakesTheCreatureWhoseHitLosesTheGame() throws Exception {
        String state = mortify("Phage the Untouchable;Baneslayer Angel;Plains", 40);
        assertTrue(in(play(true, 2, 1, state), 1, "graveyard", "Phage the Untouchable"));
    }

    @Test
    void doorToNothingnessIsRemovedOnceItCanBePaidFor() throws Exception {
        String lands = ";Plains;Plains;Island;Island;Swamp;Swamp;Mountain;Mountain;Forest;Forest";
        String state = "activeplayer=p0|activephase=MAIN1|p0life=40|p0hand=Putrefy|p0battlefield=Swamp;Swamp;Forest"
                + "|p1life=40|p1battlefield=Door to Nothingness;Baneslayer Angel%s|" + LIBRARIES;
        assertTrue(in(play(true, 2, 1, String.format(state, lands)), 1, "graveyard", "Door to Nothingness"));
        assertTrue(in(play(true, 2, 1, String.format(state, ";Plains")), 1, "graveyard", "Baneslayer Angel"));
    }

    @Test
    void theAnswerIsCastBeforeAnythingElseUsesTheMana() throws Exception {
        String state = "activeplayer=p0|activephase=MAIN1|p0life=40|p0hand=Chaos Warp;Shivan Dragon"
                + "|p0battlefield=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain|p1life=52"
                + "|p1battlefield=Test of Endurance;Plains|" + LIBRARIES;
        for (boolean on : new boolean[] {false, true}) {
            List<ObjectNode> events = new ArrayList<>();
            play(on, 2, 0, events, state);
            String first = events.stream().filter(e -> e.path("type").asText().equals("spell_cast")).findFirst()
                    .map(e -> e.path("source").path("card").asText()).orElse("");
            assertEquals(on ? "Chaos Warp" : "Shivan Dragon", first);
        }
    }

    @Test
    void anAttackGoesOutWhenTheGameIsLostOtherwise() throws Exception {
        // four bears into two bigger blockers: a bad attack, but two get through and 52 becomes 48
        String state = "activeplayer=p0|activephase=MAIN1|p0life=8|p0battlefield=" + "Grizzly Bears;Grizzly Bears;"
                + "Grizzly Bears;Grizzly Bears;Forest|p1life=%d|p1battlefield=Test of Endurance;Craw Wurm;Craw Wurm;Plains|"
                + LIBRARIES;
        assertEquals(52, life(play(false, 2, 0, String.format(state, 52)), 1));
        assertEquals(48, life(play(true, 2, 0, String.format(state, 52)), 1));
        assertEquals(70, life(play(true, 2, 0, String.format(state, 70)), 1), "no attack reaches 49 from there");
    }

    private static int life(JsonNode result, int seat) {
        return result.path("players").path(seat).path("life").asInt();
    }

    /** Whether seat 0 took the card in its own turn. */
    private static boolean drewForPeace(boolean on, int counters) throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.players = 2;
        req.rules.aiAltWins = on;
        req.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40", "p0battlefield=Swamp",
                "p1battlefield=Peace in Our Time|Counters:PEACE=" + counters + ";Plains",
                "p0library=Swamp;Swamp;Swamp;Swamp;Swamp;Swamp;Swamp;Swamp", "p1library=Plains;Plains;Plains");
        JsonNode r = new PuzzleRunner().run(req, e -> { });
        return r.path("players").path(0).path("zones").path("library").size() == 7;
    }

    @Test
    void opponentsStopFeedingPeaceInOurTime() throws Exception {
        assertTrue(drewForPeace(false, 8), "before: always took the card");
        assertFalse(drewForPeace(true, 8), "a card is not worth the ninth counter");
        assertTrue(drewForPeace(true, 2), "early on the card is free");
    }

    @Test
    void coalitionVictoryIsKeptUntilItWins() throws Exception {
        String state = "activeplayer=p0|activephase=MAIN1|p0life=40|p0hand=Coalition Victory"
                + "|p0battlefield=Plains;Plains;Plains;Island;Swamp;Mountain;Forest;Forest%s|p1life=40|" + LIBRARIES;
        for (boolean on : new boolean[] {false, true}) {
            List<ObjectNode> events = new ArrayList<>();
            play(on, 2, 0, events, String.format(state, ""));
            assertEquals(!on, events.stream().anyMatch(e -> e.path("type").asText().equals("spell_cast")),
                    "cast with no creatures, rule " + on);
        }
        assertTrue(won(play(true, 2, 0, String.format(state, ";Progenitus")), 0), "all five colours and land types");
    }

    // --- every card Forge knows ---

    private static Card put(String name, Player p, ZoneType zone) {
        Card c = Card.fromPaperCard(FModel.getMagicDb().getCommonCards().getCard(name), p);
        p.getZone(zone).add(c);
        return c;
    }

    /** Each card alone on seat 1's otherwise empty board at 40 life: the script is read without errors. */
    @Test
    void everyAlternateWinCardIsRead() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        Map<String, Double> seen = new TreeMap<>();
        List<Boolean> hits = new ArrayList<>();
        Throwable[] crash = new Throwable[1];
        Thread t = new Thread(() -> {
            try {
                List<RegisteredPlayer> players = new ArrayList<>();
                for (int i = 0; i < 2; i++) {
                    RegisteredPlayer rp = new RegisteredPlayer(new Deck());
                    rp.setStartingLife(40);
                    String profile = GameRunner.derivedProfile("", "altwins", AiProps.ALT_WIN_DEFENSE, "true");
                    rp.setPlayer(GamePlayerUtil.createAiPlayer("Seat" + i, i, profile));
                    players.add(rp);
                }
                GameRules rules = new GameRules(GameType.Constructed);
                Game game = new Match(rules, players, "altwin").createGame();
                Player p = game.getPlayers().get(1);
                for (PaperCard pc : FModel.getMagicDb().getCommonCards().getUniqueCards()) {
                    String text = pc.getRules().getOracleText();
                    if (!text.contains("win the game") && !text.contains("wins the game") && !text.contains("loses the game")
                            && !text.contains("lose the game")) {
                        continue;
                    }
                    Card c = Card.fromPaperCard(pc, p);
                    p.getZone(ZoneType.Battlefield).add(c);
                    seen.put(pc.getName(), WinThreat.progress(c));
                    if (pc.getName().equals("Azor's Elocutors")) {
                        c.setCounters(CounterType.getType("FILIBUSTER"), 4);
                        seen.put("Azor's Elocutors at 4", WinThreat.progress(c));
                    }
                    if (pc.getName().equals("Nicol Bolas, Dragon-God")) {
                        c.setCounters(CounterType.getType("LOYALTY"), 8);
                        seen.put("Nicol Bolas at 8", WinThreat.progress(c));
                    }
                    p.getZone(ZoneType.Battlefield).remove(c);
                }
                // a hit that loses the game: the creature's own ability, or an emblem's for every creature
                Player me = game.getPlayers().get(0);
                Card phage = put("Phage the Untouchable", p, ZoneType.Battlefield);
                Card bear = put("Grizzly Bears", p, ZoneType.Battlefield);
                hits.add(WinThreat.killsOnHit(me, phage));
                hits.add(WinThreat.killsOnHit(me, bear));
                Card emblem = put("Vraska, Golgari Queen", p, ZoneType.Command);
                emblem.addTrigger(TriggerHandler.parseTrigger(emblem.getSVar("TrigDamage"), emblem, true));
                hits.add(WinThreat.killsOnHit(me, bear));
            } catch (Throwable e) {
                crash[0] = e;
            }
        }, "Game altwin test");
        t.start();
        t.join();
        if (crash[0] != null) {
            throw new AssertionError(crash[0]);
        }
        System.out.println("alternate wins: " + seen);
        assertTrue(seen.size() > 60, seen.toString());
        assertEquals(List.of(true, false, true), hits, "Phage, a bear, a bear with Vraska's emblem");
        assertEquals(1.0, seen.get("Nicol Bolas at 8"), 0.001);
        assertEquals(0.0, seen.get("Door to Nothingness"), 0.001, "no mana for it");
        assertEquals(0.8, seen.get("Test of Endurance"), 0.001);
        assertEquals(1.0, seen.get("Felidar Sovereign"), 0.001);
        assertEquals(40 / 55.0, seen.get("Angel of Destiny"), 0.001);
        assertEquals(1.0, seen.get("Azor's Elocutors at 4"), 0.001, "the upkeep adds the fifth counter");
        assertEquals(0.0, seen.get("Archfiend of the Dross"), 0.001, "its own controller loses");
        assertTrue(seen.get("Mayael's Aria") < 1, "no creature with power 20");
        assertTrue(seen.get("The Cinematic Phoenix") < 0.5, "its cost is not on the board");
        assertTrue(seen.get("Battle of Wits") < 0.1);
        assertTrue(seen.get("Helix Pinnacle") < 0.1);
        assertTrue(seen.get("Revel in Riches") < 0.1);
    }
}
