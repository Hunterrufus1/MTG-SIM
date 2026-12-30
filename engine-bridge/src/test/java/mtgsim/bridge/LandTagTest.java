package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.node.ObjectNode;

/**
 * A land tagged "cast early" is the land drop before any other land. Each test plays the same puzzle without and with
 * the tag. Needs Forge's assets (skipped otherwise).
 */
class LandTagTest {
    private static final String FIELD = "Field of the Dead";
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

    private static DeckHints early(String card) {
        return DeckHintsTest.hints(List.of(), Map.of(card, List.of("cast_early")));
    }

    private static ObjectNode play(DeckHints hints, String battlefield, String hand) throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        return BlinkTest.play(0, hints, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=" + battlefield, "p0hand=" + hand, "p0library=Island;Divination;Island;Divination",
                "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest");
    }

    private static boolean played(ObjectNode r, String land) {
        return !BlinkTest.zone(r, 0, "hand").contains(land) && BlinkTest.zone(r, 0, "battlefield").contains(land);
    }

    @Test
    void taggedLandIsPlayedBeforeIslands() throws Exception {
        // an Island would cast Divination this turn; Field of the Dead enters tapped
        ObjectNode plain = play(null, "Swamp;Swamp", FIELD + ";Island;Divination");
        assertTrue(played(plain, "Island"), plain.toString());
        assertFalse(played(plain, FIELD), plain.toString());
        ObjectNode tagged = play(early(FIELD), "Swamp;Swamp", FIELD + ";Island;Divination");
        assertTrue(played(tagged, FIELD), tagged.toString());
        assertFalse(played(tagged, "Island"), tagged.toString());
    }

    @Test
    void taggedLandIsPlayedFirstWithPlentyOfMana() throws Exception {
        String seven = "Island;Island;Island;Island;Swamp;Swamp;Swamp";
        ObjectNode plain = play(null, seven, FIELD + ";Plains;Counterspell");
        assertTrue(played(plain, "Plains"), plain.toString());
        ObjectNode tagged = play(early(FIELD), seven, FIELD + ";Plains;Counterspell");
        assertTrue(played(tagged, FIELD), tagged.toString());
        assertFalse(played(tagged, "Plains"), tagged.toString());
    }

    @Test
    void taggedLandIsPlayedFirstWithLookAhead() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "land-lookahead";
        req.commander = true;
        req.turns = 0;
        req.rules.aiFlatMc = true;
        req.hints = new java.util.ArrayList<>(List.of(early(FIELD)));
        req.state = List.of("activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Swamp;Swamp", "p0hand=" + FIELD + ";Island;Divination",
                "p0library=Island;Divination;Island;Divination", "p1battlefield=Forest",
                "p1library=Forest;Forest;Forest;Forest");
        ObjectNode r = new PuzzleRunner().run(req, e -> { });
        assertTrue(played(r, FIELD), r.toString());
        assertFalse(played(r, "Island"), r.toString());
    }

    @Test
    void taggedSpellWithALandOnItsBackIsNotPlayedAsALandFirst() throws Exception {
        ObjectNode r = play(early("Agadeem's Awakening // Agadeem, the Undercrypt"), "Swamp",
                "Agadeem's Awakening;Island");
        assertTrue(played(r, "Island"), r.toString());
    }
}
