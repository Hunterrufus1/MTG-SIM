package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.util.List;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.node.ObjectNode;

/**
 * Combos the deck's owner lists (deck hints, forge/patches/0033): with look-ahead off, the AI puts a listed combo
 * together once its other cards are in play and the mana pays for the rest, even where its own logic would not cast
 * the card (an Aura goes on the combo's own creature). Plays puzzles, so it needs Forge's assets (skipped otherwise).
 */
class ComboHintsTest {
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

    /** Pacifism is no card to put on your own Grizzly Bears: only a combo listed by the owner makes the AI do it. */
    static final String[] STATE = {"activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40",
        "p0battlefield=Grizzly Bears;Plains;Plains;Plains", "p0hand=Pacifism",
        "p0library=Plains;Plains;Plains;Plains;Plains;Plains", "p1battlefield=Forest",
        "p1library=Forest;Forest;Forest;Forest;Forest;Forest"};

    static DeckHints combo(String... cards) {
        DeckHints h = new DeckHints();
        h.combos = List.of(List.of(cards));
        return h;
    }

    @Test
    void listedComboIsPutTogether() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        ObjectNode r = BlinkTest.play(1, combo("Grizzly Bears", "Pacifism"), STATE);
        assertTrue(BlinkTest.cast("Pacifism"), "the AI did not put the combo together: " + r);
    }

    @Test
    void withoutTheComboTheAiPlaysAsBefore() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        ObjectNode r = BlinkTest.play(1, new DeckHints(), STATE);
        assertFalse(BlinkTest.cast("Pacifism"), r.toString());
    }

    @Test
    void aComboWithACardMissingIsNotStarted() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        // the third card is in the library: nothing to put together yet
        ObjectNode r = BlinkTest.play(1, combo("Grizzly Bears", "Pacifism", "Glorious Anthem"), STATE);
        assertFalse(BlinkTest.cast("Pacifism"), r.toString());
    }

    /** A combo of four cards: three already in play, the fourth in hand. */
    static final String[] FOUR = {"activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40",
        "p0battlefield=Grizzly Bears;Glorious Anthem;Llanowar Elves;Plains;Plains;Plains", "p0hand=Pacifism",
        "p0library=Plains;Plains;Plains;Plains;Plains;Plains", "p1battlefield=Forest",
        "p1library=Forest;Forest;Forest;Forest;Forest;Forest"};

    @Test
    void aComboOfFourCardsIsPutTogether() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        ObjectNode r = BlinkTest.play(1, combo("Grizzly Bears", "Glorious Anthem", "Llanowar Elves", "Pacifism"), FOUR);
        assertTrue(BlinkTest.cast("Pacifism"), "the AI did not put the four card combo together: " + r);
    }

    @Test
    void aComboOfFiveCardsWithOneMissingIsNotStarted() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        // the fifth card is nowhere in reach
        ObjectNode r = BlinkTest.play(1,
                combo("Grizzly Bears", "Glorious Anthem", "Llanowar Elves", "Pacifism", "Serra Angel"), FOUR);
        assertFalse(BlinkTest.cast("Pacifism"), r.toString());
    }
}
