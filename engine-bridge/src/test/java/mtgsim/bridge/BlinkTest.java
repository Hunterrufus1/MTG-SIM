package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

/**
 * Blink: a commander exiled by a blink comes back instead of going to the command zone, and a card tagged
 * "blink" is what the AI's blink spells pick. Plays puzzles, so it needs Forge's assets (skipped otherwise).
 */
class BlinkTest {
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

    /** The events of the last puzzle played. */
    static List<ObjectNode> lastEvents = List.of();

    static boolean cast(String card) {
        return lastEvents.stream().anyMatch(e -> e.path("type").asText().equals("spell_cast")
                && e.path("source").path("card").asText().equals(card));
    }

    static boolean activated(String card) {
        return lastEvents.stream().anyMatch(e -> e.path("type").asText().equals("ability_activated")
                && e.path("source").path("card").asText().equals(card));
    }

    /** The targets of the last ability the card's trigger or activation used, as the log writes them. */
    static String target(String card) {
        String out = "";
        for (ObjectNode e : lastEvents) {
            if (e.path("type").asText().equals("ability_activated")
                    && e.path("source").path("card").asText().equals(card)) {
                out = e.path("targets").asText();
            }
        }
        return out;
    }

    static ObjectNode play(int turns, DeckHints hints, String... state) throws Exception {
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "blink";
        req.commander = true;
        req.turns = turns;
        req.state = List.of(state);
        if (hints != null) {
            req.hints = new ArrayList<>(List.of(hints));
        }
        List<ObjectNode> events = new ArrayList<>();
        ObjectNode r = new PuzzleRunner().run(req, events::add);
        lastEvents = events;
        return r;
    }

    static List<String> zone(ObjectNode result, int seat, String zone) {
        List<String> out = new ArrayList<>();
        for (JsonNode n : result.get("players").get(seat).get("zones").get(zone)) {
            out.add(n.asText());
        }
        return out;
    }

    @Test
    void commanderBlinkedUntilTheEndStepComesBack() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Otherworldly Journey returns the creature at the next end step: the commander must wait in exile for it,
        // not go to the command zone.
        ObjectNode r = play(1, null, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Mulldrifter|IsCommander;Plains;Plains", "p0hand=Otherworldly Journey",
                "p0library=Plains;Plains;Plains;Plains;Plains;Plains", "p1battlefield=Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        assertTrue(zone(r, 0, "graveyard").contains("Otherworldly Journey"), "the AI did not cast it: " + r);
        assertTrue(zone(r, 0, "battlefield").contains("Mulldrifter"), r.toString());
    }

    @Test
    void commanderBlinkedAtOnceComesBack() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        ObjectNode r = play(0, null, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Mulldrifter|IsCommander;Plains", "p0hand=Cloudshift",
                "p0library=Plains;Plains;Plains;Plains;Plains;Plains", "p1battlefield=Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        assertTrue(zone(r, 0, "graveyard").contains("Cloudshift"), "the AI did not cast it: " + r);
        assertTrue(zone(r, 0, "battlefield").contains("Mulldrifter"), r.toString());
    }

    static ObjectNode cloudshift(DeckHints hints) throws Exception {
        return play(0, hints, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Mulldrifter;Wood Elves;Plains", "p0hand=Cloudshift",
                "p0library=Forest;Forest;Forest;Forest;Forest;Forest", "p1battlefield=Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
    }

    @Test
    void blinkTagPicksTheTarget() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Untagged, Forge blinks the creature it values most (Mulldrifter, which draws two). Tagged, Wood Elves goes
        // instead and puts a Forest from the library onto the battlefield.
        ObjectNode plain = cloudshift(null);
        assertTrue(zone(plain, 0, "graveyard").contains("Cloudshift"), "the AI did not cast it: " + plain);
        assertEquals(4, zone(plain, 0, "library").size(), plain.toString());

        ObjectNode tagged = cloudshift(DeckHintsTest.hints(List.of(), Map.of("Wood Elves", List.of("blink"))));
        assertTrue(zone(tagged, 0, "graveyard").contains("Cloudshift"), "the AI did not cast it: " + tagged);
        assertEquals(5, zone(tagged, 0, "library").size(), tagged.toString());
        assertTrue(zone(tagged, 0, "battlefield").contains("Forest"), tagged.toString());
    }

    @Test
    void dontBlinkTagIsLeftAlone() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Untagged, Cloudshift blinks Mulldrifter (it draws two). Tagged "don't blink", Mulldrifter stays put and
        // Wood Elves is blinked instead (it fetches a Forest).
        ObjectNode tagged = cloudshift(DeckHintsTest.hints(List.of(), Map.of("Mulldrifter", List.of("no_blink"))));
        assertTrue(zone(tagged, 0, "graveyard").contains("Cloudshift"), "the AI did not cast it: " + tagged);
        assertEquals(5, zone(tagged, 0, "library").size(), tagged.toString());
        assertTrue(zone(tagged, 0, "battlefield").contains("Forest"), tagged.toString());
    }

    @Test
    void blinkWithOnlyDontBlinkTargetsIsNotCast() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        ObjectNode r = play(0, DeckHintsTest.hints(List.of(), Map.of("Mulldrifter", List.of("no_blink"))),
                "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Mulldrifter;Plains", "p0hand=Cloudshift",
                "p0library=Forest;Forest;Forest;Forest;Forest;Forest", "p1battlefield=Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        // (the puzzle's empty-hand start discards it at cleanup, so check the log for the cast)
        assertTrue(!cast("Cloudshift"), "Cloudshift was cast with only a don't-blink target: " + r);
        assertEquals(6, zone(r, 0, "library").size(), r.toString());
    }

    @Test
    void exileUntilLeavesKeepsTheEngineOnTheBattlefield() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Abdel exiles any number of our other nonland permanents until he leaves. The Background commander, the
        // sacrifice outlet and Altar of the Brood (it mills when they come back) stay; Mulldrifter goes.
        ObjectNode r = play(0, null, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Candlekeep Sage|IsCommander;Phyrexian Altar;Altar of the Brood;Mulldrifter;"
                        + "Plains;Plains;Plains;Plains;Plains",
                "p0hand=Abdel Adrian, Gorion's Ward",
                "p0library=Plains;Plains;Plains;Plains;Plains;Plains", "p1battlefield=Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest");
        assertTrue(cast("Abdel Adrian, Gorion's Ward"), "the AI did not cast Abdel: " + r);
        List<String> field = zone(r, 0, "battlefield");
        assertTrue(field.contains("Candlekeep Sage"), r.toString());
        assertTrue(field.contains("Phyrexian Altar"), r.toString());
        assertTrue(field.contains("Altar of the Brood"), r.toString());
        assertTrue(zone(r, 0, "exile").contains("Mulldrifter"), r.toString());
    }

    static ObjectNode archaeomancer(DeckHints hints) throws Exception {
        return play(0, hints, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Island;Island;Island;Island", "p0hand=Archaeomancer",
                "p0graveyard=Austere Command;Cloudshift",
                "p0library=Island;Island;Island;Island;Island;Island", "p1battlefield=Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
    }

    @Test
    void blinkThemeTakesBackTheBlinkSpell() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Without hints Archaeomancer takes back the most expensive spell; with the blink theme, the blink spell.
        // (the puzzle's empty-hand start discards the card at cleanup, so read the trigger's target from the log)
        ObjectNode plain = archaeomancer(null);
        assertTrue(cast("Archaeomancer"), "the AI did not cast Archaeomancer: " + plain);
        assertTrue(target("Archaeomancer").contains("Austere Command"), target("Archaeomancer"));
        archaeomancer(DeckHintsTest.hints(List.of("blink"), Map.of()));
        assertTrue(target("Archaeomancer").contains("Cloudshift"), target("Archaeomancer"));
    }

    @Test
    void untapLandsTriggerDoesNotStopTheCast() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Peregrine Drake's "untap up to five lands" was judged before the cast, with nothing tapped, and the AI's no
        // kept the Drake in hand for good
        ObjectNode r = play(0, null, "activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40",
                "p0battlefield=Island;Island;Island;Island;Island", "p0hand=Peregrine Drake",
                "p0library=Island;Island;Island;Island;Island;Island", "p1battlefield=Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        assertTrue(zone(r, 0, "battlefield").contains("Peregrine Drake"), r.toString());
    }
    static ObjectNode niko(String creature) throws Exception {
        return play(0, null, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Niko, Light of Hope;" + creature + ";Plains;Plains;Island",
                "p0library=Island;Island;Island;Island;Island;Island", "p1battlefield=Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
    }

    @Test
    void nikoBlinksACreatureWithAnEtb() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Niko's {2},{T} exiles our creature until the next end step (the Shards copy it meanwhile). Its next step is
        // a Clone, not the return, so Forge read it as exiling our own creature and never used it.
        ObjectNode r = niko("Mulldrifter");
        assertTrue(activated("Niko, Light of Hope"), "Niko was not used: " + r);
        assertTrue(zone(r, 0, "battlefield").contains("Mulldrifter"), r.toString());
        assertEquals(4, zone(r, 0, "library").size(), "Mulldrifter's return should draw two: " + r);
    }

    @Test
    void nikoLeavesAVanillaCreatureAlone() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        ObjectNode r = niko("Grizzly Bears");
        assertTrue(!activated("Niko, Light of Hope"), "Niko blinked a creature with no ETB: " + r);
        assertTrue(zone(r, 0, "battlefield").contains("Grizzly Bears"), r.toString());
    }
}
