package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/** The AI removes a card that gives the opponent's other creatures lifelink first (Forge patch 0046). */
class LifelinkSourcesTest {
    @BeforeAll
    static void init() {
        CantLoseTest.init();
    }

    private static List<String> removed(boolean on, String lands, String spell, int life, String theirs) throws Exception {
        return CantLoseTest.removed(r -> r.aiLifelinkSources = on, lands, spell, life, theirs);
    }

    @Test
    void theLordThatGivesLifelinkGoesBeforeABiggerCreature() throws Exception {
        String swords = "Swords to Plowshares";
        String alone = "Lyra Dawnbringer;Ghalta, Primal Hunger";
        String withAngels = alone + ";Serra Angel;Serra Angel;Serra Angel";
        assertEquals(List.of("Ghalta, Primal Hunger"), removed(true, "Plains", swords, 40, alone));
        assertEquals(List.of("Ghalta, Primal Hunger"), removed(false, "Plains", swords, 40, withAngels));
        assertEquals(List.of("Lyra Dawnbringer"), removed(true, "Plains", swords, 40, withAngels));
    }

    @Test
    void anEnchantmentThatGivesLifelinkGoesBeforeACostlierArtifact() throws Exception {
        String theirs = "True Conviction;Akroma's Memorial;Serra Angel;Serra Angel;Serra Angel";
        assertEquals(List.of("Akroma's Memorial"), removed(false, "Plains;Plains", "Disenchant", 40, theirs));
        assertEquals(List.of("True Conviction"), removed(true, "Plains;Plains", "Disenchant", 40, theirs));
    }
}
