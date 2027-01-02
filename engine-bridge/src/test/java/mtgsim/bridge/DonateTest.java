package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.node.ObjectNode;

/**
 * The donate theme and the tags "give away" and "never give away" (Forge patch 0044): what the AI gives to opponents,
 * to whom and when. Plays puzzles, so it needs Forge's assets (skipped otherwise).
 */
class DonateTest {
    private static final DeckHints THEME = DeckHintsTest.hints(List.of("donate"), Map.of());
    private static final String LIB = String.join(";", Collections.nCopies(20, "Plains"));

    @BeforeAll
    static void init() {
        BlinkTest.init();
    }

    @BeforeEach
    void needsAssets() {
        String assets = System.getProperty("mtgsim.forge.assets");
        assumeTrue(assets != null && !assets.isEmpty() && !assets.startsWith("${"), "MTGSIM_FORGE_ASSETS not set");
    }

    /** Plays a puzzle for the given number of players; everyone has a library and 40 life unless the state says so. */
    private static ObjectNode play(int players, int turns, DeckHints hints, String... state) throws Exception {
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "donate";
        req.commander = true;
        req.players = players;
        req.turns = turns;
        List<String> lines = new ArrayList<>(Arrays.asList(state));
        for (int p = 0; p < players; p++) {
            String life = "p" + p + "life=";
            String lib = "p" + p + "library=";
            if (lines.stream().noneMatch(l -> l.startsWith(life))) {
                lines.add(life + "40");
            }
            if (lines.stream().noneMatch(l -> l.startsWith(lib))) {
                lines.add(lib + LIB);
            }
        }
        req.state = lines;
        if (hints != null) {
            req.hints = new ArrayList<>(List.of(hints));
        }
        List<ObjectNode> events = new ArrayList<>();
        ObjectNode r = new PuzzleRunner().run(req, events::add);
        BlinkTest.lastEvents = events;
        return r;
    }

    private static boolean has(ObjectNode r, int seat, String zone, String card) {
        return BlinkTest.zone(r, seat, zone).contains(card);
    }

    private static int winner(ObjectNode r) {
        for (int seat = 0; seat < r.get("players").size(); seat++) {
            if (r.get("players").get(seat).path("won").asBoolean()) {
                return seat;
            }
        }
        return -1;
    }

    private static DeckHints tags(Map<String, List<String>> cards) {
        return DeckHintsTest.hints(List.of(), cards);
    }

    // ------------------------------------------------------------------------------------------ Zedruu, Donate

    private static final String ZEDRUU = "p0battlefield=Zedruu the Greathearted|IsCommander;Steel Golem;Plateau;Tundra;"
            + "Volcanic Island;";

    @Test
    void zedruuGivesAwayTheHarmfulCard() throws Exception {
        String[] state = {"activeplayer=p0", "activephase=MAIN1", ZEDRUU};
        ObjectNode r = play(2, 0, THEME, state);
        assertTrue(has(r, 1, "battlefield", "Steel Golem"), r.toString());
    }

    @Test
    void harmfulCardGoesToTheStrongestOpponentAndASpareToTheWeakest() throws Exception {
        String[] table = {"activeplayer=p0", "activephase=MAIN1", "p1battlefield=Forest",
                "p2battlefield=Forest;Colossal Dreadmaw;Colossal Dreadmaw;Colossal Dreadmaw"};
        List<String> golem = new ArrayList<>(List.of(table));
        golem.add(ZEDRUU);
        ObjectNode r = play(3, 0, THEME, golem.toArray(new String[0]));
        assertTrue(has(r, 2, "battlefield", "Steel Golem"), r.toString());
        List<String> clue = new ArrayList<>(List.of(table));
        clue.add(ZEDRUU.replace("Steel Golem", "T:c_a_food_sac"));
        r = play(3, 0, THEME, clue.toArray(new String[0]));
        assertTrue(BlinkTest.zone(r, 1, "battlefield").stream().anyMatch(n -> n.startsWith("Food")), r.toString());
    }

    @Test
    void withNothingToSpareZedruuGivesNothing() throws Exception {
        ObjectNode r = play(2, 0, THEME, "activeplayer=p0", "activephase=MAIN1",
                ZEDRUU.replace("Steel Golem", "Serra Angel"));
        assertEquals(List.of(), BlinkTest.zone(r, 1, "battlefield"), r.toString());
    }

    @Test
    void spareLandsAreGivenOnceSevenAreInPlay() throws Exception {
        String lands = "Plains;Plains;Plains;Plains";
        ObjectNode r = play(2, 0, THEME, "activeplayer=p0", "activephase=MAIN1",
                ZEDRUU.replace("Steel Golem", lands));
        assertEquals(List.of("Plains"), BlinkTest.zone(r, 1, "battlefield"), r.toString());
        r = play(2, 0, THEME, "activeplayer=p0", "activephase=MAIN1",
                ZEDRUU.replace("Steel Golem", "Plains;Plains;Plains"));
        assertEquals(List.of(), BlinkTest.zone(r, 1, "battlefield"), r.toString());
    }

    @Test
    void sparesStopBeforeZedruuDrawsTheWholeLibrary() throws Exception {
        ObjectNode r = play(2, 0, THEME, "activeplayer=p0", "activephase=MAIN1",
                ZEDRUU.replace("Steel Golem", "T:c_a_food_sac"), "p0library=Plains;Plains;Plains;Plains;Plains;Plains");
        assertEquals(List.of(), BlinkTest.zone(r, 1, "battlefield"), r.toString());
    }

    @Test
    void tagsSayWhatIsGivenAndWhatIsNot() throws Exception {
        String state = ZEDRUU.replace("Steel Golem", "Serra Angel");
        ObjectNode r = play(2, 0, tags(Map.of("Serra Angel", List.of("donate"))), "activeplayer=p0",
                "activephase=MAIN1", state);
        assertTrue(has(r, 1, "battlefield", "Serra Angel"), r.toString());
        r = play(2, 0, DeckHintsTest.hints(List.of("donate"), Map.of("Steel Golem", List.of("no_donate"))),
                "activeplayer=p0", "activephase=MAIN1", ZEDRUU);
        assertTrue(has(r, 0, "battlefield", "Steel Golem"), r.toString());
    }

    @Test
    void harmlessOfferingGivesIllusionsToThePlayerWithTheLeastLife() throws Exception {
        ObjectNode r = play(3, 0, THEME, "activeplayer=p0", "activephase=MAIN1",
                "p0battlefield=Illusions of Grandeur;Mountain;Mountain;Mountain", "p0hand=Harmless Offering",
                "p2life=18", "p1battlefield=Colossal Dreadmaw");
        assertTrue(has(r, 2, "battlefield", "Illusions of Grandeur"), r.toString());
    }

    @Test
    void aDonateSpellIsKeptForACardMeantToBeGiven() throws Exception {
        String board = "p0battlefield=Zedruu the Greathearted|IsCommander;T:c_a_food_sac;Mountain;Mountain;Mountain";
        play(2, 0, THEME, "activeplayer=p0", "activephase=MAIN1", board, "p0hand=Harmless Offering");
        assertFalse(BlinkTest.cast("Harmless Offering"), "spent on a Food");
    }

    @Test
    void aHarmfulCardWaitsInHandForAWayToGiveIt() throws Exception {
        ObjectNode r = play(2, 0, THEME, "activeplayer=p0", "activephase=MAIN1",
                "p0battlefield=Mountain;Mountain;Mountain", "p0hand=Steel Golem");
        assertFalse(has(r, 0, "battlefield", "Steel Golem"), r.toString());
        r = play(2, 0, THEME, "activeplayer=p0", "activephase=MAIN1",
                "p0battlefield=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain",
                "p0hand=Steel Golem;Harmless Offering");
        assertTrue(has(r, 1, "battlefield", "Steel Golem"), r.toString());
    }

    @Test
    void demonicPactIsGivenBeforeLosingIsTheLastChoice() throws Exception {
        // two upkeeps use good modes; Zedruu then hands over what is left, and the opponent runs out of them
        ObjectNode r = play(2, 0, THEME, "activeplayer=p0", "activephase=MAIN1",
                ZEDRUU.replace("Steel Golem", "Demonic Pact"));
        assertTrue(has(r, 0, "battlefield", "Demonic Pact"), "given too early: " + r);
        r = play(2, 8, THEME, "activeplayer=p0", "activephase=MAIN1",
                ZEDRUU.replace("Steel Golem", "Demonic Pact"));
        assertEquals(0, winner(r), r.toString());
    }

    // ------------------------------------------------------------------------------------------ The Beamtown Bullies

    private static final String BULLIES = "p0battlefield=The Beamtown Bullies|IsCommander";

    @Test
    void levelerUnderAnOpponentLosesThemTheGame() throws Exception {
        String[] state = {"activeplayer=p0", "activephase=MAIN2", BULLIES, "p0graveyard=Leveler;Colossal Dreadmaw"};
        ObjectNode r = play(2, 1, THEME, state);
        assertEquals(0, winner(r), r.toString());
    }

    @Test
    void withoutTheThemeTheBulliesDontFindLeveler() throws Exception {
        ObjectNode r = play(2, 1, new DeckHints(), "activeplayer=p0", "activephase=MAIN2", BULLIES,
                "p0graveyard=Leveler");
        assertTrue(has(r, 0, "graveyard", "Leveler"), "Forge now plays it by itself: " + r);
    }

    @Test
    void aBigCreatureIsLentOnlyWhenItCanAttackSomeoneElse() throws Exception {
        String grave = "p0graveyard=Colossal Dreadmaw;Grizzly Bears";
        ObjectNode r = play(3, 1, THEME, "activeplayer=p0", "activephase=MAIN2", BULLIES, grave);
        assertTrue(has(r, 0, "exile", "Colossal Dreadmaw"), r.toString());
        assertEquals(40, r.get("players").get(0).path("life").asInt(), r.toString());
        assertEquals(34, r.get("players").get(2).path("life").asInt(), r.toString());
        r = play(2, 1, THEME, "activeplayer=p0", "activephase=MAIN2", BULLIES, grave);
        assertTrue(has(r, 0, "graveyard", "Colossal Dreadmaw"), r.toString());
    }

    @Test
    void levelerIsNeverCastNorReanimatedForItself() throws Exception {
        for (String spell : List.of("Reanimate", "Animate Dead")) {
            ObjectNode r = play(2, 0, THEME, "activeplayer=p0", "activephase=MAIN1",
                    "p0battlefield=Swamp;Swamp;Swamp;Swamp;Swamp;Swamp", "p0hand=Leveler;" + spell,
                    "p0graveyard=Leveler;Grizzly Bears");
            assertFalse(has(r, 0, "battlefield", "Leveler"), spell + ": " + r);
            assertTrue(has(r, 0, "battlefield", "Grizzly Bears"), spell + ": " + r);
        }
    }

    @Test
    void entombFindsWhatTheBulliesLend() throws Exception {
        ObjectNode r = play(2, 0, THEME, "activeplayer=p0", "activephase=MAIN2",
                BULLIES + ";Swamp", "p0hand=Entomb",
                "p0library=Plains;Serra Angel;Leveler;Colossal Dreadmaw;Plains;Plains");
        assumeTrue(BlinkTest.cast("Entomb"), "the AI held Entomb");
        assertTrue(has(r, 0, "graveyard", "Leveler"), r.toString());
    }

    // ------------------------------------------------------------------------------------------ Jon, Blim, exchanges

    @Test
    void jonIrenicusGivesASpareCreatureInAPodOnly() throws Exception {
        String board = "p0battlefield=Jon Irenicus, Shattered One|IsCommander;Grizzly Bears";
        ObjectNode r = play(3, 1, THEME, "activeplayer=p0", "activephase=MAIN2", board);
        assertFalse(has(r, 0, "battlefield", "Grizzly Bears"), r.toString());
        r = play(2, 1, THEME, "activeplayer=p0", "activephase=MAIN2", board);
        assertTrue(has(r, 0, "battlefield", "Grizzly Bears"), r.toString());
    }

    @Test
    void blimGivesTheHarmfulCardNotTheCheapestOne() throws Exception {
        ObjectNode r = play(2, 0, THEME, "activeplayer=p0", "activephase=MAIN1",
                "p0battlefield=Blim, Comedic Genius|IsCommander;Steel Golem;Memnite;Swamp");
        assertTrue(has(r, 1, "battlefield", "Steel Golem"), r.toString());
    }

    @Test
    void pucasMischiefTradesDown() throws Exception {
        ObjectNode r = play(2, 2, THEME, "activeplayer=p1", "activephase=MAIN2",
                "p0battlefield=Puca's Mischief;Steel Golem", "p1battlefield=Baleful Strix;Dragon's Claw");
        assertTrue(has(r, 1, "battlefield", "Steel Golem"), r.toString());
        assertTrue(has(r, 0, "battlefield", "Baleful Strix"), r.toString());
    }
}
