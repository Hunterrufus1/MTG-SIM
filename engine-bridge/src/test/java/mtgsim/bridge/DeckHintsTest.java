package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import java.util.Map;
import java.util.Set;

import org.junit.jupiter.api.Test;

class DeckHintsTest {
    static DeckHints hints(List<String> themes, Map<String, List<String>> cards) {
        DeckHints h = new DeckHints();
        h.themes = themes;
        h.cards = cards;
        return h;
    }

    @Test
    void rejectsUnknownThemesAndTags() {
        assertThrows(IllegalArgumentException.class, () -> hints(List.of("tempo"), Map.of()).validate());
        assertThrows(IllegalArgumentException.class,
                () -> hints(List.of("tokens", "counters", "storm"), Map.of()).validate());
        assertThrows(IllegalArgumentException.class,
                () -> hints(List.of(), Map.of("Sol Ring", List.of("protect"))).validate());
        hints(List.of("discard", "lifegain"), Map.of("Sol Ring", List.of("cast_early", "key"))).validate();
    }

    @Test
    void onlyForgesOwnThemesGoToItsCommanderPlan() {
        assertEquals("TOKENS,GRAVEYARD", hints(List.of("tokens", "reanimator"), Map.of()).forgeStrategies());
        assertEquals("COUNTERS", hints(List.of("lifegain", "counters"), Map.of()).forgeStrategies());
        assertNull(hints(List.of("discard", "storm"), Map.of()).forgeStrategies());
    }

    @Test
    void cardsFitThemesByRulesTextOrCreatureType() {
        Set<String> none = Set.of();
        assertTrue(DeckHints.fits("discard", "Each opponent discards a card.", none, none));
        assertTrue(DeckHints.fits("lifegain", "Whenever you gain life, draw a card.", none, none));
        assertTrue(DeckHints.fits("tokens", "Create two 1/1 green Elf Warrior creature tokens.", none, none));
        assertFalse(DeckHints.fits("lifegain", "Destroy target creature.", none, none));
        assertTrue(DeckHints.fits("tribal", "", Set.of("Elf", "Druid"), Set.of("Elf")));
        assertFalse(DeckHints.fits("tribal", "", Set.of("Goblin"), Set.of("Elf")));
    }

    @Test
    void emptyHintsChangeNothing() {
        assertTrue(new DeckHints().isEmpty());
        assertTrue(hints(List.of(), Map.of("Sol Ring", List.of())).isEmpty());
        assertFalse(hints(List.of("tokens"), Map.of()).isEmpty());
    }
}
