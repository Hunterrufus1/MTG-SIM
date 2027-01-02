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
        hints(List.of("blink"), Map.of("Mulldrifter", List.of("blink"), "Wood Elves", List.of("no_blink"))).validate();
        assertThrows(IllegalArgumentException.class,
                () -> hints(List.of(), Map.of("Mulldrifter", List.of("blink", "no_blink"))).validate());
        hints(List.of("donate"), Map.of("Leveler", List.of("donate"), "Sol Ring", List.of("no_donate"))).validate();
        assertThrows(IllegalArgumentException.class,
                () -> hints(List.of(), Map.of("Leveler", List.of("donate", "no_donate"))).validate());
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
        assertTrue(DeckHints.fits("blink", "Exile target creature you control, then return that card to the battlefield "
                + "under its owner's control.", none, none));
        assertTrue(DeckHints.fits("blink", "Flying\nWhen Mulldrifter enters, draw two cards.", none, none));
        assertTrue(DeckHints.fits("blink", "Whenever another creature you control enters, you gain 1 life.", none, none));
        assertFalse(DeckHints.fits("blink", "Flying\nWhen this creature dies, draw a card.", none, none));
        assertFalse(DeckHints.fits("blink", "This land enters tapped.", none, none));
        assertTrue(DeckHints.fits("tribal", "", Set.of("Elf", "Druid"), Set.of("Elf")));
        assertFalse(DeckHints.fits("tribal", "", Set.of("Goblin"), Set.of("Elf")));
    }

    @Test
    void tagsOnTwoFacedCardsAreFoundByForgesName() {
        DeckHints h = hints(List.of(), Map.of("Agadeem's Awakening // Agadeem, the Undercrypt", List.of("tutor"),
                "Fire // Ice", List.of("keep"), "Sol Ring", List.of("key")));
        h.validate();
        assertEquals(List.of("tutor"), h.tagsOf("Agadeem's Awakening"));
        assertEquals(List.of("keep"), h.tagsOf("Fire // Ice"));
        assertEquals(List.of("key"), h.tagsOf("Sol Ring"));
        assertEquals(List.of(), h.tagsOf("Agadeem"));
    }

    @Test
    void emptyHintsChangeNothing() {
        assertTrue(new DeckHints().isEmpty());
        assertTrue(hints(List.of(), Map.of("Sol Ring", List.of())).isEmpty());
        assertFalse(hints(List.of("tokens"), Map.of()).isEmpty());
    }

    @Test
    void combosAreTwoToTenDifferentCards() {
        DeckHints h = new DeckHints();
        h.combos = List.of(List.of("Kiki-Jiki, Mirror Breaker", "Pestermite"),
                List.of("Abdel Adrian, Gorion's Ward", "Phyrexian Altar", "Ashnod's Altar"),
                List.of("Abdel Adrian, Gorion's Ward", "Phyrexian Altar", "Peregrine Drake", "Archaeomancer"),
                List.of("A", "B", "C", "D", "E", "F", "G", "H", "I", "J"));
        h.validate();
        assertFalse(h.isEmpty());
        for (List<String> bad : List.of(List.of("Sol Ring"), List.of("A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K"),
                List.of("Sol Ring", "Sol Ring"),
                List.of("A && B", "C"))) {
            DeckHints b = new DeckHints();
            b.combos = List.of(bad);
            assertThrows(IllegalArgumentException.class, b::validate, bad.toString());
        }
    }

    @Test
    void combosGoToForgeAsOneDeckHintInForgesNames() {
        DeckHints h = new DeckHints();
        assertNull(h.combosHint(n -> n));
        h.combos = List.of(List.of("Kiki-Jiki, Mirror Breaker", "Pestermite"),
                List.of("Delver of Secrets // Insectile Aberration", "Sol Ring", "Basalt Monolith"));
        String hint = h.combosHint(n -> n.contains(" // ") ? n.substring(0, n.indexOf(" // ")) : n);
        assertEquals("Kiki-Jiki, Mirror Breaker && Pestermite ;; Delver of Secrets && Sol Ring && Basalt Monolith", hint);
        // the same split Forge's ComboCatalog.parseDeckHint makes
        String[] combos = hint.split(";;");
        assertEquals(2, combos.length);
        assertEquals(3, combos[1].split("&&").length);
    }

    // ------------------------------------------------------------------------------------------ reading the cards

    private static int enter(String name, String text) {
        return DeckHints.harmfulEnter(DeckHints.selfText(name, text));
    }

    private static boolean harmful(String name, String text) {
        return DeckHints.harmful(DeckHints.selfText(name, text));
    }

    @Test
    void rulesTextSaysWhatHarms() {
        assertEquals(3, enter("Leveler", "When Leveler enters, exile all cards from your library."));
        assertEquals(3, enter("Phage the Untouchable",
                "When Phage the Untouchable enters, if you didn't cast it from your hand, you lose the game."));
        assertEquals(2, enter("Eater of Days", "Flying, trample\nWhen this creature enters, you skip your next two turns."));
        assertEquals(1, enter("Hunted Horror",
                "Trample\nWhen Hunted Horror enters, target opponent creates two 3/3 green Centaur creature tokens."));
        assertEquals(0, enter("Mulldrifter", "Flying\nWhen Mulldrifter enters, draw two cards."));
        assertEquals(0, enter("Ox of Agonas", "When Ox of Agonas enters, discard your hand, then draw three cards."));
        assertEquals(0, enter("Wormfang Manta", "When Wormfang Manta enters, you skip your next turn.\n"
                + "When Wormfang Manta leaves the battlefield, you take an extra turn after this one."));
        assertTrue(harmful("Steel Golem", "You can't cast creature spells."));
        assertTrue(harmful("Abyssal Persecutor",
                "Flying, trample\nYou can't win the game and your opponents can't lose the game."));
        assertTrue(harmful("Pitiless Horde", "At the beginning of your upkeep, you lose 2 life."));
        assertTrue(harmful("Demonic Pact", "At the beginning of your upkeep, choose one that hasn't been chosen —\n"
                + "• Draw two cards.\n• You lose the game."));
        assertFalse(harmful("Phyrexian Arena", "At the beginning of your upkeep, you draw a card and you lose 1 life."));
        assertFalse(harmful("Platinum Angel", "You can't lose the game and your opponents can't win the game."));
        assertFalse(harmful("Jace Reawakened",
                "You can't cast this spell during your first, second, or third turns of the game."));
    }
}
