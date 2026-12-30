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
 * A card tagged "tutor" is what the AI takes when it searches its library. Each test plays the same puzzle without and
 * with the tag. Needs Forge's assets (skipped otherwise).
 */
class TutorTagTest {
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

    private static final String SWAMPS = "Swamp;Swamp;Swamp;Swamp";

    private static DeckHints tutor(String... cards) {
        Map<String, List<String>> tags = new java.util.LinkedHashMap<>();
        for (String c : cards) {
            tags.put(c, List.of("tutor"));
        }
        return DeckHintsTest.hints(List.of(), tags);
    }

    private static ObjectNode play(DeckHints hints, String battlefield, String hand, String library) throws Exception {
        return play(0, hints, battlefield, hand, library);
    }

    private static ObjectNode play(int turns, DeckHints hints, String battlefield, String hand, String library)
            throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        return BlinkTest.play(turns, hints, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=" + battlefield, "p0hand=" + hand, "p0library=" + library,
                "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest");
    }

    private static boolean has(ObjectNode r, String zone, String card) {
        return BlinkTest.zone(r, 0, zone).contains(card);
    }

    /** In hand, or already cast from it. */
    private static boolean got(ObjectNode r, String card) {
        return !has(r, "library", card);
    }

    @Test
    void demonicTutorTakesTheTaggedCard() throws Exception {
        String library = "Grave Titan;Sol Ring;Phyrexian Arena;Swamp;Swamp";
        ObjectNode plain = play(null, "Swamp;Swamp", "Demonic Tutor;Swamp", library);
        assertTrue(has(plain, "graveyard", "Demonic Tutor"), "not cast: " + plain);
        assertFalse(got(plain, "Phyrexian Arena"), plain.toString());
        ObjectNode tagged = play(tutor("Phyrexian Arena"), "Swamp;Swamp", "Demonic Tutor;Swamp", library);
        assertTrue(got(tagged, "Phyrexian Arena"), tagged.toString());
    }

    @Test
    void fetchLandTakesTheTaggedLand() throws Exception {
        String library = "Watery Grave;Underground Sea;Sunken Hollow;Island;Swamp";
        for (String land : List.of("Watery Grave", "Underground Sea", "Swamp")) {
            ObjectNode r = play(tutor(land), "Polluted Delta;Forest", "Grave Titan", library);
            assertTrue(has(r, "battlefield", land), land + ": " + r);
        }
    }

    @Test
    void aCardAlreadyInPlayIsNotFetchedAgain() throws Exception {
        ObjectNode r = play(tutor("Phyrexian Arena", "Sol Ring"), "Swamp;Swamp;Phyrexian Arena", "Demonic Tutor;Swamp",
                "Grave Titan;Phyrexian Arena;Sol Ring;Swamp");
        assertTrue(got(r, "Sol Ring"), r.toString());
        assertFalse(got(r, "Phyrexian Arena"), r.toString());
    }

    @Test
    void ofTwoTaggedCardsTheOneItCanCastSoonComesFirst() throws Exception {
        ObjectNode r = play(tutor("Griselbrand", "Phyrexian Arena"), "Swamp;Swamp", "Demonic Tutor;Swamp",
                "Griselbrand;Phyrexian Arena;Swamp");
        assertTrue(got(r, "Phyrexian Arena"), r.toString());
        assertFalse(got(r, "Griselbrand"), r.toString());
    }

    @Test
    void theLastPieceOfAListedComboComesBeforeATaggedCard() throws Exception {
        DeckHints h = tutor("Phyrexian Arena");
        h.combos = List.of(List.of("Exquisite Blood", "Sanguine Bond"));
        ObjectNode r = play(h, "Swamp;Swamp;Exquisite Blood", "Demonic Tutor", "Phyrexian Arena;Sanguine Bond;Swamp");
        assertTrue(got(r, "Sanguine Bond"), r.toString());
        assertFalse(got(r, "Phyrexian Arena"), r.toString());
    }

    @Test
    void lookingAtTheTopCardsKeepsTheTaggedCard() throws Exception {
        String library = "Grave Titan;Phyrexian Arena;Sol Ring;Swamp;Swamp;Swamp;Swamp;Swamp";
        ObjectNode r = play(tutor("Phyrexian Arena"), "Island;Island", "Impulse", library);
        assertTrue(BlinkTest.cast("Impulse"), "not cast: " + r);
        assertTrue(got(r, "Phyrexian Arena"), r.toString());
    }

    @Test
    void vampiricTutorIsCastForATaggedCardOnly() throws Exception {
        String library = "Swamp;".repeat(20) + "Phyrexian Arena;Grave Titan";
        play(null, SWAMPS, "Vampiric Tutor", library);
        assertFalse(BlinkTest.cast("Vampiric Tutor"), "Forge now casts it by itself: the special case can go");
        // on to the AI's next turn, when it draws the card the tutor put on top of its library
        ObjectNode r = play(2, tutor("Phyrexian Arena"), SWAMPS, "Vampiric Tutor", library);
        assertTrue(BlinkTest.cast("Vampiric Tutor"), "not cast: " + r);
        assertTrue(got(r, "Phyrexian Arena"), r.toString());
    }

    @Test
    void entombPutsATaggedCreatureInTheGraveyardButNotOtherCards() throws Exception {
        String library = "Griselbrand;Phyrexian Arena;Grave Titan;Swamp";
        ObjectNode creature = play(tutor("Grave Titan"), "Swamp", "Entomb", library);
        assumeTrue(BlinkTest.cast("Entomb"), "the AI held Entomb");
        assertTrue(has(creature, "graveyard", "Grave Titan"), creature.toString());
        ObjectNode other = play(tutor("Phyrexian Arena"), "Swamp", "Entomb", library);
        assertFalse(has(other, "graveyard", "Phyrexian Arena"), other.toString());
    }

    @Test
    void theTagWorksOnATwoFacedCardByItsFullName() throws Exception {
        ObjectNode r = play(tutor("Agadeem's Awakening // Agadeem, the Undercrypt"), "Swamp;Swamp", "Demonic Tutor;Swamp",
                "Grave Titan;Agadeem's Awakening;Sol Ring;Swamp");
        assertTrue(got(r, "Agadeem's Awakening"), r.toString());
    }
}
