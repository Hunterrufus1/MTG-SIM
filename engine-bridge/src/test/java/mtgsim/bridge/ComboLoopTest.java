package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.util.List;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.node.ObjectNode;

/**
 * Loops of combos the deck's owner lists (deck hints, forge/patches/0034): once the combo is on the table, the AI
 * goes round it while each round gains something. Plays puzzles, so it needs Forge's assets (skipped otherwise).
 */
class ComboLoopTest {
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

    static DeckHints combo(String... cards) {
        DeckHints h = new DeckHints();
        h.combos = List.of(List.of(cards));
        return h;
    }

    static boolean lost(ObjectNode r, int seat) {
        return r.get("players").get(seat).get("lost").asBoolean();
    }

    static long events(String type) {
        return BlinkTest.lastEvents.stream().filter(e -> e.path("type").asText().equals(type)).count();
    }

    @Test
    void splinterTwinOnPestermiteMakesAnArmy() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        ObjectNode r = BlinkTest.play(1, combo("Pestermite", "Splinter Twin"), "activeplayer=p0", "activephase=MAIN1",
                "p0life=40", "p1life=40", "p0battlefield=Pestermite|Id:1;Splinter Twin|AttachedTo:1;Island;Mountain",
                "p0library=Island;Island;Island;Island;Island;Island", "p1battlefield=Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        assertTrue(lost(r, 1), "the loop did not kill: " + r);
        assertTrue(events("combo_assembled") == 1, "combo_assembled logged " + events("combo_assembled") + " times");
    }

    @Test
    void splinterTwinWithoutTheComboListedStopsShort() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        // Forge's own Twin logic stops after about fifteen copies: not enough for 40 life
        ObjectNode r = BlinkTest.play(1, new DeckHints(), "activeplayer=p0", "activephase=MAIN1",
                "p0life=40", "p1life=40", "p0battlefield=Pestermite|Id:1;Splinter Twin|AttachedTo:1;Island;Mountain",
                "p0library=Island;Island;Island;Island;Island;Island", "p1battlefield=Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        assertFalse(lost(r, 1), "Forge's own Twin logic now kills: this test no longer shows the change");
    }

    static final String[] ABDEL = {"activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40",
        "p0command=Abdel Adrian, Gorion's Ward|IsCommander",
        "p0battlefield=Phyrexian Altar;Altar of the Brood;Peregrine Drake;Plains;Plains;Plains;Plains;Plains;Plains",
        "p0library=Plains;Plains;Plains;Plains;Plains;Plains", "p1battlefield=Forest",
        "p1library=Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest"};

    static long casts(String card) {
        return BlinkTest.lastEvents.stream().filter(e -> e.path("type").asText().equals("spell_cast")
                && e.path("source").path("card").asText().equals(card)).count();
    }

    /**
     * Abdel Adrian exiles Peregrine Drake for a Soldier; Phyrexian Altar sacrifices Abdel, the Drake comes back and
     * untaps five lands, Abdel goes to the command zone and is cast again; every card entering mills one with Altar
     * of the Brood. Without the combo listed Abdel is cast once.
     */
    @Test
    void abdelAndPhyrexianAltarGoRound() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        ObjectNode before = BlinkTest.play(1, new DeckHints(), ABDEL);
        long castsBefore = casts("Abdel Adrian, Gorion's Ward");
        int libBefore = before.get("players").get(1).get("zones").get("library").size();
        ObjectNode r = BlinkTest.play(1, combo("Abdel Adrian, Gorion's Ward", "Phyrexian Altar", "Peregrine Drake"), ABDEL);
        long castsAfter = casts("Abdel Adrian, Gorion's Ward");
        int libAfter = r.get("players").get(1).get("zones").get("library").size();
        assertTrue(castsAfter >= 3 && castsAfter > castsBefore, "Abdel cast " + castsAfter + " times: " + r);
        assertTrue(libAfter < libBefore, "no more milled: " + libBefore + " -> " + libAfter);
    }

    static final String[] FLICKER = {"activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40",
        "p0hand=Archaeomancer", "p0graveyard=Ghostly Flicker",
        "p0battlefield=Peregrine Drake;Altar of the Brood;Island;Island;Island;Island;Island;Island;Island;Island",
        "p0library=Island;Island;Island;Island;Island;Island", "p1battlefield=Forest",
        "p1library=Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest"};

    /**
     * Archaeomancer takes back Ghostly Flicker, which blinks Archaeomancer and Peregrine Drake: the Drake untaps five
     * lands, Archaeomancer takes the Flicker back again, Altar of the Brood mills two a round. The first step (casting
     * Archaeomancer) gains nothing by itself; the rounds after it mill the opponent out.
     */
    @Test
    void archaeomancerAndGhostlyFlickerMillOut() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        ObjectNode r = BlinkTest.play(2, combo("Ghostly Flicker", "Archaeomancer", "Peregrine Drake"), FLICKER);
        long flickers = casts("Ghostly Flicker");
        assertTrue(flickers >= 5, "Ghostly Flicker cast " + flickers + " times: " + r);
        assertTrue(lost(r, 1), "the opponent was not milled out: " + r);
        // the report's combo stat: the combo is logged once, when its last card is in play or cast
        assertTrue(events("combo_assembled") == 1, "combo_assembled logged " + events("combo_assembled") + " times");
    }
}
