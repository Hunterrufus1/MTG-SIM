package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.io.File;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.node.ObjectNode;

import forge.deck.Deck;
import forge.deck.DeckSection;
import forge.deck.io.DeckSerializer;
import forge.item.PaperCard;

/**
 * Plays real games. Needs Forge's assets: run with MTGSIM_FORGE_ASSETS=/path/to/forge/forge-gui.
 * Skipped otherwise.
 */
class EngineTest {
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

    static DeckSpec precon(String fileName) {
        Deck d = DeckSerializer.fromFile(new File(assets, "res/quest/commanderprecons/" + fileName));
        DeckSpec spec = new DeckSpec();
        spec.name = d.getName();
        for (Map.Entry<PaperCard, Integer> e : d.get(DeckSection.Commander)) {
            spec.commanders.add(e.getKey().getName());
        }
        for (Map.Entry<PaperCard, Integer> e : d.getMain()) {
            spec.cards.add(new DeckSpec.Entry(e.getKey().getName(), e.getValue()));
        }
        return spec;
    }

    static GameRunner.Request duel(long seed) {
        GameRunner.Request r = new GameRunner.Request();
        r.gameId = "test-" + seed;
        r.decks.add(precon("Elven Empire [KHC] [2021].dck"));
        r.decks.add(precon("Arcane Wizardry [C17] [2017].dck"));
        r.seatOrder = List.of(0, 1);
        r.seed = seed;
        return r;
    }

    @Test
    void sameSeedSameGame() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        GameRunner runner = new GameRunner();
        List<String> a = new ArrayList<>();
        List<String> b = new ArrayList<>();
        ObjectNode ra = runner.run(duel(11), e -> a.add(e.toString()));
        ObjectNode rb = runner.run(duel(11), e -> b.add(e.toString()));
        assertFalse(a.isEmpty());
        assertEquals(a, b);
        ra.remove("duration_ms");
        rb.remove("duration_ms");
        assertEquals(ra, rb);
    }

    @Test
    void seatZeroStartsAndResultIsComplete() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request req = duel(5);
        req.seatOrder = List.of(1, 0);
        ObjectNode r = new GameRunner().run(req, e -> { });
        assertEquals(0, r.get("starting_seat").asInt());
        assertEquals(2, r.get("players").size());
        assertEquals(1, r.get("players").get(0).get("slot").asInt());
        String reason = r.get("end_reason").asText();
        assertTrue(List.of("win", "draw", "turn_cap").contains(reason), reason);
    }

    @Test
    void turnCapEndsGameAsDraw() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request req = duel(3);
        req.rules.turnCap = 3;
        List<ObjectNode> events = new ArrayList<>();
        ObjectNode r = new GameRunner().run(req, events::add);
        assertEquals("turn_cap", r.get("end_reason").asText());
        assertEquals(3, r.get("rounds").asInt());
        assertTrue(r.get("winner_seat").isNull());
        assertEquals("game_end", events.get(events.size() - 1).get("type").asText());
    }

    @Test
    void startingLifeApplies() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request req = duel(4);
        req.rules.startingLife = 20;
        req.rules.turnCap = 2;
        List<ObjectNode> events = new ArrayList<>();
        new GameRunner().run(req, events::add);
        ObjectNode start = events.stream().filter(e -> e.get("type").asText().equals("game_start")).findFirst().orElseThrow();
        assertEquals(20, start.get("state").get("life").get(0).asInt());
        assertEquals(20, start.get("state").get("life").get(1).asInt());
    }

    @Test
    void unknownCardIsRejected() {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request req = duel(1);
        req.decks.get(0).cards.add(new DeckSpec.Entry("Definitely Not A Card", 1));
        Exception e = org.junit.jupiter.api.Assertions.assertThrows(Exception.class, () -> new GameRunner().run(req, x -> { }));
        assertTrue(String.valueOf(e.getMessage()).contains("Definitely Not A Card"));
    }

    @Test
    void twoFacedCardsUseForgesNames() {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Scryfall names every two-faced card "Front // Back"; Forge knows transforming and modal
        // double-faced cards by the front face and split cards by both halves.
        assertEquals("Liliana, Heretical Healer",
                GameRunner.forgeName("Liliana, Heretical Healer // Liliana, Defiant Necromancer"));
        assertEquals("Agadeem's Awakening", GameRunner.forgeName("Agadeem's Awakening // Agadeem, the Undercrypt"));
        assertEquals("Fire // Ice", GameRunner.forgeName("Fire // Ice"));
        assertEquals(null, GameRunner.forgeName("Definitely Not // A Card"));
    }

    @Test
    void stuckGameIsStoppedEarly() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request req = duel(7);
        req.rules.maxActionSeconds = 2;
        // the event sink runs on the game thread, so sleeping in it stalls the game like a stuck AI.
        // Without the stall check the game would carry on after the sleep and end normally.
        ObjectNode r = new GameRunner().run(req, e -> {
            if (e.get("type").asText().equals("turn_start") && e.get("turn").asInt() == 2) {
                try {
                    Thread.sleep(10_000);
                } catch (InterruptedException ex) {
                    Thread.currentThread().interrupt();
                }
            }
        });
        assertEquals("timeout", r.get("end_reason").asText());
        assertTrue(r.get("error").asText().contains("no game action for "), r.toString());
    }

    static ObjectNode deckPlan(List<ObjectNode> events, int seat) {
        return events.stream()
                .filter(e -> e.get("type").asText().equals("deck_plan") && e.get("seat").asInt() == seat)
                .findFirst().orElseThrow();
    }

    @Test
    void forcedArchetypeReachesForge() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request req = duel(6);
        req.rules.turnCap = 2;
        req.decks.get(0).archetype = "Control";
        List<ObjectNode> events = new ArrayList<>();
        new GameRunner().run(req, events::add);
        assertEquals("control", deckPlan(events, 0).get("archetype").asText());
        assertTrue(deckPlan(events, 0).get("forced").asBoolean());
        assertFalse(deckPlan(events, 1).get("forced").asBoolean());
    }

    static List<String> play(GameRunner.Request req) throws Exception {
        List<String> out = new ArrayList<>();
        new GameRunner().run(req, e -> {
            if (!e.get("type").asText().equals("deck_plan")) {
                out.add(e.toString());
            }
        });
        return out;
    }

    @Test
    void forcedArchetypeChangesPlay() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Elves reads as ramp. Forced to burn, the AI judges opening hands (and ramp payoffs) by another plan, so
        // some of these short games must go differently. Same seeds, so any difference comes from the setting.
        int changed = 0;
        for (long seed = 1; seed <= 6; seed++) {
            GameRunner.Request plain = duel(seed);
            plain.rules.turnCap = 4;
            GameRunner.Request forced = duel(seed);
            forced.rules.turnCap = 4;
            forced.decks.get(0).archetype = "burn";
            if (!play(plain).equals(play(forced))) {
                changed++;
            }
        }
        assertTrue(changed > 0, "forcing the archetype changed none of 6 games");
    }

    @Test
    void unknownArchetypeIsRejected() {
        DeckSpec d = new DeckSpec();
        d.archetype = "tempo";
        Exception e = org.junit.jupiter.api.Assertions.assertThrows(IllegalArgumentException.class, d::forcedArchetype);
        assertTrue(e.getMessage().contains("tempo"));
        d.archetype = " ";
        assertEquals(null, d.forcedArchetype());
    }

    @Test
    void themesReachForgesCommanderPlan() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request req = duel(6);
        req.rules.turnCap = 2;
        req.decks.get(0).hints = DeckHintsTest.hints(List.of("counters", "lifegain"), Map.of());
        List<ObjectNode> events = new ArrayList<>();
        new GameRunner().run(req, events::add);
        ObjectNode plan = deckPlan(events, 0);
        assertTrue(plan.get("themes_forced").asBoolean());
        assertEquals("counters", plan.get("strategies").get(0).asText());
        assertEquals(1, plan.get("strategies").size()); // lifegain is ours, not Forge's
        assertFalse(deckPlan(events, 1).get("themes_forced").asBoolean());
    }

    @Test
    void hintsChangePlay() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Same seeds with and without hints, look-ahead off: a theme and a tag change which spells the AI casts first.
        int changed = 0;
        for (long seed = 1; seed <= 4; seed++) {
            GameRunner.Request plain = duel(seed);
            plain.rules.turnCap = 8;
            GameRunner.Request hinted = duel(seed);
            hinted.rules.turnCap = 8;
            hinted.decks.get(0).hints = DeckHintsTest.hints(List.of("tokens"),
                    Map.of("Wood Elves", List.of("cast_early", "key")));
            if (!play(plain).equals(play(hinted))) {
                changed++;
            }
        }
        assertTrue(changed > 0, "hints changed none of 4 games");
    }

    static GameRunner.Request pod(long seed) {
        GameRunner.Request r = new GameRunner.Request();
        r.gameId = "pod-" + seed;
        r.decks.add(precon("Elven Empire [KHC] [2021].dck"));
        r.decks.add(precon("Arcane Wizardry [C17] [2017].dck"));
        r.decks.add(precon("Draconic Domination [C17] [2017].dck"));
        r.decks.add(precon("Death Toll [DSC] [2024].dck"));
        r.seatOrder = List.of(0, 1, 2, 3);
        r.seed = seed;
        return r;
    }

    @Test
    void threatScoresAreLoggedEachTurn() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request req = pod(3);
        req.rules.turnCap = 2;
        List<ObjectNode> events = new ArrayList<>();
        new GameRunner().run(req, events::add);
        ObjectNode first = events.stream().filter(e -> e.get("type").asText().equals("turn_start")).findFirst().get();
        assertEquals(4, first.get("threats").size());
        for (int seat = 0; seat < 4; seat++) {
            // 40 life and a seven-card hand are worth 60 + 105 before anything is on the battlefield
            assertTrue(first.get("threats").get(String.valueOf(seat)).asInt() >= 120, first.toString());
        }
    }

    @Test
    void threatScoringChangesPlay() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Same seeds with threat scoring off and on: whom the AI attacks and what it removes must differ somewhere.
        int changed = 0;
        for (long seed = 1; seed <= 3; seed++) {
            GameRunner.Request off = pod(seed);
            off.rules.turnCap = 7;
            off.rules.aiThreatScoring = false;
            GameRunner.Request on = pod(seed);
            on.rules.turnCap = 7;
            if (!play(off).equals(play(on))) {
                changed++;
            }
        }
        assertTrue(changed > 0, "threat scoring changed none of 3 games");
    }

    @Test
    void crackBackChangesPlay() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Same seeds with the crack-back check off and on: what the AI keeps home must differ somewhere.
        int changed = 0;
        for (long seed = 1; seed <= 3; seed++) {
            GameRunner.Request off = pod(seed);
            off.rules.turnCap = 8;
            off.rules.aiCrackBack = false;
            GameRunner.Request on = pod(seed);
            on.rules.turnCap = 8;
            on.rules.aiCrackBack = true;
            if (!play(off).equals(play(on))) {
                changed++;
            }
        }
        assertTrue(changed > 0, "the crack-back check changed none of 3 games");
    }

    @Test
    void commanderHandRule() {
        // size, lands, castable ramp, castable plays of mana value 3 or less, commander castable by turn 4
        assertTrue(forge.ai.simulation.OpeningHand.CommanderHand.keeps(7, 3, 1, 1, false), "three lands and a rock");
        assertTrue(forge.ai.simulation.OpeningHand.CommanderHand.keeps(7, 4, 0, 0, true), "four lands and a cheap commander");
        assertFalse(forge.ai.simulation.OpeningHand.CommanderHand.keeps(7, 4, 0, 0, false), "four lands, nothing to cast");
        assertTrue(forge.ai.simulation.OpeningHand.CommanderHand.keeps(7, 2, 1, 1, false), "two lands and a rock");
        assertTrue(forge.ai.simulation.OpeningHand.CommanderHand.keeps(7, 2, 0, 2, false), "two lands and two cheap plays");
        assertFalse(forge.ai.simulation.OpeningHand.CommanderHand.keeps(7, 2, 0, 1, true), "two lands, one play");
        assertFalse(forge.ai.simulation.OpeningHand.CommanderHand.keeps(7, 1, 1, 3, true), "one land");
        assertFalse(forge.ai.simulation.OpeningHand.CommanderHand.keeps(7, 6, 0, 1, true), "six lands");
        assertTrue(forge.ai.simulation.OpeningHand.CommanderHand.keeps(7, 5, 0, 1, false), "five lands and a play");
        assertFalse(forge.ai.simulation.OpeningHand.CommanderHand.keeps(6, 5, 0, 1, true), "five lands of six");
        assertTrue(forge.ai.simulation.OpeningHand.CommanderHand.keeps(5, 2, 0, 0, false), "five cards, two lands");
        assertFalse(forge.ai.simulation.OpeningHand.CommanderHand.keeps(5, 1, 0, 2, false), "five cards, one land");
        assertTrue(forge.ai.simulation.OpeningHand.CommanderHand.keeps(4, 0, 0, 0, false), "four cards are always kept");
    }

    @Test
    void commanderMulliganKeepsPlayableHands() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        int hands = 0;
        for (long seed = 1; seed <= 6; seed++) {
            GameRunner.Request req = pod(seed);
            req.rules.turnCap = 2;
            List<ObjectNode> events = new ArrayList<>();
            new GameRunner().run(req, events::add);
            ObjectNode opening = events.stream().filter(e -> "opening_hands".equals(e.get("type").asText()))
                    .findFirst().orElseThrow();
            for (com.fasterxml.jackson.databind.JsonNode p : opening.get("players")) {
                int size = p.get("size").asInt();
                int lands = p.get("lands").asInt();
                assertEquals(size, p.get("cards").size());
                if (size >= 6) {
                    hands++;
                    // the first player has not drawn yet, so the kept hand is what the mulligan rule saw (a land that is no early
                    // mana, Temple of the False God, may be a sixth land)
                    assertTrue(lands >= 2 && lands <= size - 1, "kept " + lands + " lands of " + size + ": " + p);
                }
            }
        }
        assertTrue(hands >= 20, "too few hands checked: " + hands);
    }

    @Test
    void spellTimingChangesPlay() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Same seeds with spell timing off and on: when the spell-heavy decks cast their instants must differ somewhere.
        int changed = 0;
        for (long seed = 1; seed <= 3; seed++) {
            GameRunner.Request off = pod(seed);
            off.rules.turnCap = 8;
            off.rules.aiSpellTiming = false;
            GameRunner.Request on = pod(seed);
            on.rules.turnCap = 8;
            on.rules.aiSpellTiming = true;
            if (!play(off).equals(play(on))) {
                changed++;
            }
        }
        assertTrue(changed > 0, "spell timing changed none of 3 games");
    }

    @Test
    void podLookaheadDoesNotReadTribalAsAggro() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Arcane Wizardry (seat 1) has a tribal commander: Forge reads it as aggro unless the pod look-ahead is on
        for (boolean pod : new boolean[] {false, true}) {
            GameRunner.Request req = pod(4);
            req.rules.turnCap = 2;
            req.rules.aiPodLookahead = pod;
            List<ObjectNode> events = new ArrayList<>();
            new GameRunner().run(req, events::add);
            String arch = deckPlan(events, 1).get("archetype").asText();
            assertEquals(pod ? "midrange" : "aggro", arch, "pod look-ahead " + pod);
        }
    }

    @Test
    void podLookaheadChangesLookAheadPlay() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Same seeds with look-ahead on one seat: averaging the opponents must change what that seat does somewhere.
        int changed = 0;
        for (long seed = 1; seed <= 3; seed++) {
            GameRunner.Request off = pod(seed);
            off.rules.turnCap = 5;
            off.rules.aiFlatMcSlots = List.of(1);
            off.rules.aiPodLookahead = false;
            GameRunner.Request on = pod(seed);
            on.rules.turnCap = 5;
            on.rules.aiFlatMcSlots = List.of(1);
            on.rules.aiPodLookahead = true;
            if (!play(off).equals(play(on))) {
                changed++;
            }
        }
        assertTrue(changed > 0, "the pod look-ahead changed none of 3 games");
    }

    @Test
    void lookAheadForOneSeatOnly() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        GameRunner.Request one = duel(2);
        one.rules.turnCap = 2;
        one.rules.aiFlatMcSlots = List.of(1);
        ObjectNode r = new GameRunner().run(one, e -> { });
        for (com.fasterxml.jackson.databind.JsonNode p : r.get("players")) {
            assertEquals(p.get("slot").asInt() == 1, p.has("look_ahead"), p.toString());
        }
        int changed = 0;
        for (long seed = 1; seed <= 3; seed++) {
            GameRunner.Request plain = duel(seed);
            plain.rules.turnCap = 6;
            GameRunner.Request mc = duel(seed);
            mc.rules.turnCap = 6;
            mc.rules.aiFlatMcSlots = List.of(1);
            if (!play(plain).equals(play(mc))) {
                changed++;
            }
        }
        assertTrue(changed > 0, "look-ahead on slot 1 changed none of 3 games");
    }

    static List<ObjectNode> puzzle(String... state) throws Exception {
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "stats";
        req.state = List.of(state);
        List<ObjectNode> events = new ArrayList<>();
        new PuzzleRunner().run(req, events::add);
        return events;
    }

    @Test
    void stormPlanGoesOffAndAimsAtThePlayer() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // data/puzzles/storm-02-go-off: cheap spells and rituals first, then Grapeshot's six copies at the opponent on 5.
        // Without the storm plan the AI casts Grapeshot early and aims it at creatures.
        for (boolean plan : new boolean[] {false, true}) {
            PuzzleRunner.Request req = new PuzzleRunner.Request();
            req.puzzleId = "storm";
            req.rules.aiStormPlan = plan;
            req.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=5",
                    "p0battlefield=Mountain;Mountain;Mountain",
                    "p0hand=Grapeshot;Rite of Flame;Pyretic Ritual;Lava Dart;Gitaxian Probe;Faithless Looting",
                    "p0library=Seething Song;Desperate Ritual;Manamorphose;Opt;Mountain;Mountain;Mountain;Mountain",
                    "p1battlefield=Forest;Llanowar Elves;Grizzly Bears;Craw Wurm",
                    "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
            ObjectNode r = new PuzzleRunner().run(req, e -> { });
            boolean killed = r.get("players").get(1).get("lost").asBoolean();
            assertEquals(plan, killed, "storm plan " + plan + ": " + r);
        }
    }

    @Test
    void stormCardForCombatIsCastBeforeTheAttack() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // data/puzzles/storm-03-haze-before-combat: Haze of Rage gives three Goblins +1/+0 for 6 at an opponent on 6.
        // The storm plan used to hold it for a second main phase, where Forge's pump AI turns it down.
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "storm";
        req.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=6",
                "p0battlefield=Mountain;Mountain;Mountain;Mountain;Raging Goblin;Raging Goblin;Raging Goblin",
                "p0hand=Haze of Rage",
                "p0library=Rite of Flame;Pyretic Ritual;Desperate Ritual;Seething Song;Opt;Gitaxian Probe;Manamorphose;Grapeshot",
                "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        ObjectNode r = new PuzzleRunner().run(req, e -> { });
        assertTrue(r.get("players").get(1).get("lost").asBoolean(), r.toString());
    }

    @Test
    void castsCreativeTechniqueAndSurgeToVictory() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // data/puzzles/logic-01 and logic-02: their own AI (Shuffle, Change Zone) never casts them
        List<List<String>> puzzles = List.of(
                List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=3",
                        "p0battlefield=Mountain;Mountain;Mountain;Mountain;Mountain", "p0hand=Creative Technique",
                        "p0library=Mountain;Mountain;Lava Spike;Mountain;Mountain;Mountain",
                        "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"),
                List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=7",
                        "p0battlefield=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain;Raging Goblin;Raging Goblin",
                        "p0hand=Surge to Victory", "p0graveyard=Lava Axe;Shock",
                        "p0library=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain",
                        "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"));
        for (List<String> state : puzzles) {
            for (boolean on : new boolean[] {false, true}) {
                PuzzleRunner.Request req = new PuzzleRunner.Request();
                req.puzzleId = "logic";
                req.rules.aiCardLogic = on;
                req.state = state;
                ObjectNode r = new PuzzleRunner().run(req, e -> { });
                assertEquals(on, r.get("players").get(1).get("lost").asBoolean(), "card logic " + on + ": " + r);
            }
        }
    }

    static boolean casts(boolean flagged, String card, String hand, String battlefield) throws Exception {
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "flagged";
        req.rules.aiFlaggedPermanents = flagged;
        req.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40", "p0battlefield=" + battlefield,
                "p0hand=" + hand, "p0library=Island;Island;Island;Island;Island;Island;Island;Island",
                "p1battlefield=Forest;Grizzly Bears", "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        List<ObjectNode> events = new ArrayList<>();
        new PuzzleRunner().run(req, events::add);
        return events.stream().anyMatch(e -> "spell_cast".equals(e.path("type").asText()) && e.path("seat").asInt() == 0
                && card.equals(e.path("source").path("card").asText()));
    }

    @Test
    void castsCardsForgeFlagsAsUnplayable() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Izzet Chemister and Mirror of the Forebears are marked AI:RemoveDeck:All: without look-ahead Forge never cast them
        for (boolean flagged : new boolean[] {false, true}) {
            assertEquals(flagged, casts(flagged, "Izzet Chemister", "Izzet Chemister", "Mountain;Mountain;Mountain;Island"));
            assertEquals(flagged, casts(flagged, "Mirror of the Forebears", "Mirror of the Forebears",
                    "Island;Island;Island;Prodigal Sorcerer"));
            // Faithless Looting with lands to spare, six lands in play
            assertEquals(flagged, casts(flagged, "Faithless Looting", "Faithless Looting;Island;Island;Plains",
                    "Mountain;Mountain;Mountain;Mountain;Mountain;Mountain"));
        }
        // not with a hand of spells and no spare land
        assertFalse(casts(true, "Faithless Looting", "Faithless Looting;Gray Ogre;Lava Axe",
                "Mountain;Mountain;Mountain;Mountain"));
    }

    @Test
    void sacrificesToFinishAnOpponent() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // data/puzzles/lethal-06: the Wurms stop every attack, Goblin Bombardment throws five Goblins at 5 life
        for (boolean finish : new boolean[] {false, true}) {
            PuzzleRunner.Request req = new PuzzleRunner.Request();
            req.puzzleId = "sacrifice";
            req.rules.aiSacrificeFinish = finish;
            req.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=5",
                    "p0battlefield=Goblin Bombardment;Mountain;Raging Goblin;Raging Goblin;Raging Goblin;Raging Goblin;Raging Goblin",
                    "p0library=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain",
                    "p1battlefield=Forest;Craw Wurm;Craw Wurm;Craw Wurm;Craw Wurm;Craw Wurm;Craw Wurm",
                    "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
            ObjectNode r = new PuzzleRunner().run(req, e -> { });
            assertEquals(finish, r.get("players").get(1).get("lost").asBoolean(), "sacrifice finish " + finish + ": " + r);
        }
        // three Goblins are not enough for 5 life: nothing is thrown away
        PuzzleRunner.Request few = new PuzzleRunner.Request();
        few.puzzleId = "sacrifice";
        few.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=5",
                "p0battlefield=Goblin Bombardment;Mountain;Raging Goblin;Raging Goblin;Raging Goblin",
                "p0library=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain",
                "p1battlefield=Forest;Craw Wurm;Craw Wurm;Craw Wurm", "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        ObjectNode r = new PuzzleRunner().run(few, e -> { });
        assertEquals(5, r.get("players").get(1).get("life").asInt(), r.toString());
    }

    @Test
    void castsWindfallAndPastInFlames() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // data/puzzles/flagged-01 and flagged-02: the AI casts a flagged wheel and Past in Flames only with the rule on
        List<List<String>> puzzles = List.of(
                List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=6",
                        "p0battlefield=Volcanic Island;Volcanic Island;Volcanic Island;Mountain;Mountain",
                        "p0hand=Windfall", "p0library=Lava Spike;Lava Spike;Mountain;Mountain;Mountain;Mountain;Mountain",
                        "p1hand=Forest;Forest;Forest;Forest;Forest;Forest;Forest",
                        "p1battlefield=Forest;Craw Wurm", "p1library=Forest;Forest;Forest;Forest;Forest;Forest;Forest;Forest"),
                List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=6",
                        "p0battlefield=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain",
                        "p0hand=Past in Flames", "p0graveyard=Lava Spike;Lava Spike",
                        "p0library=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain",
                        "p1battlefield=Forest;Craw Wurm", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"));
        for (List<String> state : puzzles) {
            for (boolean on : new boolean[] {false, true}) {
                PuzzleRunner.Request req = new PuzzleRunner.Request();
                req.puzzleId = "flagged";
                req.rules.aiFlaggedSpells = on;
                req.state = state;
                ObjectNode r = new PuzzleRunner().run(req, e -> { });
                assertEquals(on, r.get("players").get(1).get("lost").asBoolean(), "flagged spells " + on + ": " + r);
            }
        }
    }

    static ObjectNode lastStats(List<ObjectNode> events, String card) {
        ObjectNode last = null;
        for (ObjectNode e : events) {
            if (e.path("type").asText().equals("card_stats") && e.path("card").path("card").asText().equals(card)) {
                last = e;
            }
        }
        return last;
    }

    @Test
    void staticAbilitiesShowInCardStats() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        List<ObjectNode> events = puzzle("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40",
                "p0battlefield=Swamp;Swamp;Swamp;Swamp;Swamp", "p0hand=Maha, Its Feathers Night",
                "p0library=Swamp;Swamp;Swamp;Swamp;Swamp;Swamp", "p1battlefield=Craw Wurm;Forest;Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        ObjectNode wurm = lastStats(events, "Craw Wurm");
        assertTrue(wurm != null, "no card_stats for Craw Wurm");
        assertEquals("6/1", wurm.get("power").asInt() + "/" + wurm.get("toughness").asInt());
        for (ObjectNode e : events) {
            if (e.path("type").asText().equals("card_stats")) {
                assertFalse(e.path("card").path("land").asBoolean(), "card_stats for a land: " + e);
            }
        }
    }

    @Test
    void reaperShrinksAndStealsOpponentsCreatures() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        List<ObjectNode> events = puzzle("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40",
                "p0battlefield=Swamp;Mountain;Forest;Swamp;Swamp", "p0hand=The Reaper, King No More",
                "p0library=Swamp;Swamp;Swamp;Swamp;Swamp;Swamp",
                "p1battlefield=Llanowar Elves;Grizzly Bears;Forest;Forest",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        // the -1/-1 counters go on the opponent's creatures (Forge's script lacked IsCurse, so the AI shrank its own)
        ObjectNode bears = lastStats(events, "Grizzly Bears");
        assertTrue(bears != null, "no card_stats for Grizzly Bears");
        assertEquals(1, bears.path("counters").path("-1/-1").asInt(), bears.toString());
        assertEquals(1, bears.get("toughness").asInt());
        ObjectNode reaper = lastStats(events, "The Reaper, King No More");
        assertEquals(0, reaper.path("counters").path("-1/-1").asInt(), reaper.toString());
        // the Elves die and come back under seat 0's control
        boolean stolen = events.stream().anyMatch(e -> e.path("type").asText().equals("zone_change")
                && e.path("card").path("card").asText().equals("Llanowar Elves")
                && e.path("from").asText().equals("Graveyard") && e.path("to").asText().equals("Battlefield")
                && e.path("seat").asInt() == 0);
        assertTrue(stolen, "Llanowar Elves didn't come back under seat 0");
    }

    private static List<String> zone(ObjectNode result, int seat, String zone) {
        List<String> names = new ArrayList<>();
        result.get("players").get(seat).get("zones").get(zone).forEach(c -> names.add(c.asText()));
        return names;
    }

    @Test
    void stolenCreaturesLeaveWithTheirOwner() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Seat 0 kills seat 1 (CR 800.4a). What seat 1 owns leaves the game, whoever controls it: Serra Angel, stolen
        // with Control Magic, and Grizzly Bears, put onto the battlefield under seat 0's control. Of the cards seat 1
        // took from seat 2, Hill Giant (Control Magic) goes back and Craw Wurm (reanimated) is exiled.
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "stolen";
        req.players = 3;
        req.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=3", "p2life=40",
                "p0hand=Lava Spike",
                "p0battlefield=Mountain;Grizzly Bears|Owner:P1;Control Magic|AttachedTo:5",
                "p1battlefield=Serra Angel|Id:5;Craw Wurm|Owner:P2;Control Magic|AttachedTo:6",
                "p2battlefield=Hill Giant|Id:6",
                "p0library=Mountain;Mountain;Mountain", "p1library=Island;Island;Island",
                "p2library=Mountain;Mountain;Mountain");
        List<ObjectNode> events = new ArrayList<>();
        ObjectNode r = new PuzzleRunner().run(req, events::add);
        assertTrue(r.get("players").get(1).get("lost").asBoolean(), "seat 1 didn't die: " + r);
        // both thefts happened before the death
        int died = 0;
        while (!events.get(died).path("type").asText().equals("player_eliminated")) {
            died++;
        }
        for (String[] theft : new String[][] {{"Serra Angel", "0"}, {"Hill Giant", "1"}}) {
            assertTrue(events.subList(0, died).stream().anyMatch(e -> e.path("type").asText().equals("control_change")
                    && e.path("card").path("card").asText().equals(theft[0])
                    && e.path("seat").asText().equals(theft[1])), theft[0] + " wasn't stolen");
        }
        assertEquals(List.of("Mountain"), zone(r, 0, "battlefield"), r.toString());
        assertEquals(List.of(), zone(r, 1, "battlefield"), r.toString());
        assertEquals(List.of("Hill Giant"), zone(r, 2, "battlefield"), r.toString());
        assertEquals(List.of("Craw Wurm"), zone(r, 2, "exile"), r.toString());
    }

    @Test
    void castsJyotiFromTheCommandZone() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Jyoti's ETB counts commander casts, its own included, but the AI judges the spell before casting it, when
        // the count is 0. Forge's token AI declined a trigger of 0 tokens, so the spell read as BadEtbEffects.
        List<ObjectNode> events = puzzle("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40",
                "p0battlefield=Forest;Forest;Island;Island", "p0command=Jyoti, Moag Ancient|IsCommander",
                "p0library=Forest;Forest;Forest;Forest;Forest;Forest",
                "p1battlefield=Forest;Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        boolean cast = events.stream().anyMatch(e -> e.path("type").asText().equals("zone_change")
                && e.path("card").path("card").asText().equals("Jyoti, Moag Ancient")
                && e.path("to").asText().equals("Battlefield"));
        assertTrue(cast, "the AI didn't cast Jyoti from the command zone");
    }
    @Test
    void geralfSacrificesForAZombie() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Geralf's token is as big as the sacrificed creature's toughness, which reads 0 until the cost is paid, and
        // Geralf has no sacrifice preference, so Forge's AI never activated it. A 0/8 wall should become an 8/8 flier.
        List<ObjectNode> events = puzzle("activeplayer=p1", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Geralf, Visionary Stitcher;Wall of Stone;Island;Island",
                "p0library=Island;Island;Island;Island;Island;Island",
                "p1battlefield=Forest;Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        boolean sacrificed = events.stream().anyMatch(e -> e.path("type").asText().equals("zone_change")
                && e.path("card").path("card").asText().equals("Wall of Stone")
                && e.path("to").asText().equals("Graveyard"));
        assertTrue(sacrificed, "the AI didn't sacrifice Wall of Stone to Geralf");
        ObjectNode zombie = lastStats(events, "Zombie Token");
        assertTrue(zombie != null, "no Zombie token was made");
        assertEquals(8, zombie.get("toughness").asInt());
    }

    @Test
    void geralfKeepsABetterCreature() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Trading Serra Angel (4/4 flier, vigilance) for a 4/4 Zombie is a loss, so the AI keeps it.
        List<ObjectNode> events = puzzle("activeplayer=p1", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Geralf, Visionary Stitcher;Serra Angel;Island;Island",
                "p0library=Island;Island;Island;Island;Island;Island",
                "p1battlefield=Forest;Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        boolean sacrificed = events.stream().anyMatch(e -> e.path("type").asText().equals("zone_change")
                && e.path("card").path("card").asText().equals("Serra Angel")
                && e.path("to").asText().equals("Graveyard"));
        assertTrue(!sacrificed, "the AI sacrificed Serra Angel for a smaller Zombie");
    }

    static PuzzleRunner.Request paidCostPuzzle(int players, boolean on, String... state) {
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "paidcost";
        req.players = players;
        req.rules.aiPaidCostAbilities = on;
        req.state = List.of(state);
        return req;
    }

    static boolean sacrificed(List<ObjectNode> events, String card) {
        return events.stream().anyMatch(e -> e.path("type").asText().equals("zone_change")
                && e.path("card").path("card").asText().equals(card) && e.path("from").asText().equals("Battlefield")
                && e.path("to").asText().equals("Graveyard"));
    }

    @Test
    void jaradDrainsForTheKill() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Jarad's drain is the sacrificed creature's power, which reads 0 until the cost is paid, and Jarad has no
        // sacrifice preference, so Forge's AI never activated it. Craw Wurm's 6 power finishes an opponent on 5.
        for (boolean on : new boolean[] {false, true}) {
            List<ObjectNode> events = new ArrayList<>();
            ObjectNode r = new PuzzleRunner().run(paidCostPuzzle(2, on, "activeplayer=p0", "activephase=MAIN2",
                    "p0life=40", "p1life=5",
                    "p0battlefield=Jarad, Golgari Lich Lord;Craw Wurm;Swamp;Swamp;Forest;Forest",
                    "p0library=Swamp;Swamp;Swamp;Swamp;Swamp;Swamp",
                    "p1battlefield=Forest;Wall of Wood", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"), events::add);
            assertEquals(on, r.get("players").get(1).get("lost").asBoolean(), "rule " + on + ": " + r);
        }
    }

    @Test
    void jaradDrainsAPodWithABigCreature() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Three opponents losing 6 each (18 life) is worth more than a vanilla 6/4.
        List<ObjectNode> events = new ArrayList<>();
        ObjectNode r = new PuzzleRunner().run(paidCostPuzzle(4, true, "activeplayer=p0", "activephase=MAIN2",
                "p0life=40", "p1life=40", "p2life=40", "p3life=40",
                "p0battlefield=Jarad, Golgari Lich Lord;Craw Wurm;Swamp;Swamp;Forest;Forest",
                "p0library=Swamp;Swamp;Swamp;Swamp;Swamp;Swamp",
                "p1library=Forest;Forest;Forest;Forest;Forest;Forest",
                "p2library=Forest;Forest;Forest;Forest;Forest;Forest",
                "p3library=Forest;Forest;Forest;Forest;Forest;Forest"), events::add);
        assertTrue(sacrificed(events, "Craw Wurm"), "Jarad didn't sacrifice Craw Wurm: " + r);
        for (int seat = 1; seat <= 3; seat++) {
            assertEquals(34, r.get("players").get(seat).get("life").asInt(), "seat " + seat + ": " + r);
        }
    }

    @Test
    void jaradKeepsACreatureWorthMoreThanTheDrain() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // One opponent on 40 losing 2 isn't worth a Grizzly Bears.
        List<ObjectNode> events = new ArrayList<>();
        new PuzzleRunner().run(paidCostPuzzle(2, true, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Jarad, Golgari Lich Lord;Grizzly Bears;Swamp;Swamp;Forest;Forest",
                "p0library=Swamp;Swamp;Swamp;Swamp;Swamp;Swamp",
                "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"), events::add);
        assertTrue(!sacrificed(events, "Grizzly Bears"), "Jarad sacrificed Grizzly Bears for 2 life");
    }

    @Test
    void boshThrowsAnArtifactAtACreature() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Bosh deals damage equal to the sacrificed artifact's mana value: giving up a Darksteel Ingot (3) to
        // kill a Hill Giant is a good trade; the AI used to never pay the sacrifice.
        List<ObjectNode> events = new ArrayList<>();
        new PuzzleRunner().run(paidCostPuzzle(2, true, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Bosh, Iron Golem;Darksteel Ingot;Mountain;Mountain;Mountain;Mountain",
                "p0library=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain",
                "p1battlefield=Forest;Hill Giant", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"), events::add);
        assertTrue(sacrificed(events, "Hill Giant"), "Bosh didn't kill Hill Giant with the Ingot");
    }

    @Test
    void pyromancyThrowsTheBigCardAtTheBestCreature() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Pyromancy's damage is the mana value of a random discard, 0 until the cost is paid, so Forge's AI never
        // activated it. With two 7-drops in hand the median discard deals 7 and kills Serra Angel.
        for (boolean on : new boolean[] {false, true}) {
            List<ObjectNode> events = new ArrayList<>();
            new PuzzleRunner().run(paidCostPuzzle(2, on, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                    "p0battlefield=Pyromancy;Mountain;Mountain;Mountain",
                    "p0hand=Akroma, Angel of Wrath;Akroma, Angel of Wrath",
                    "p0library=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain",
                    "p1battlefield=Plains;Serra Angel", "p1library=Plains;Plains;Plains;Plains;Plains;Plains"), events::add);
            assertEquals(on, sacrificed(events, "Serra Angel"), "rule " + on);
        }
    }

    @Test
    void dreadDefilerExilesTheBiggestCreatureForTheKill() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Dread Defiler's drain is the power of the creature card it exiles from the graveyard: Craw Wurm's 6 finishes
        // an opponent on 6, Grizzly Bears' 2 would not.
        for (boolean on : new boolean[] {false, true}) {
            ObjectNode r = new PuzzleRunner().run(paidCostPuzzle(2, on, "activeplayer=p0", "activephase=MAIN2",
                    "p0life=40", "p1life=6",
                    "p0battlefield=Dread Defiler;Wastes;Wastes;Wastes;Wastes",
                    "p0graveyard=Grizzly Bears;Craw Wurm",
                    "p0library=Wastes;Wastes;Wastes;Wastes;Wastes;Wastes",
                    "p1battlefield=Forest;Wall of Wood", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"), e -> { });
            assertEquals(on, r.get("players").get(1).get("lost").asBoolean(), "rule " + on + ": " + r);
        }
    }

    @Test
    void landsEdgeDiscardsASpareLandForTheKill() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Land's Edge: discard a land, 2 damage to target player. After the land drop two lands are left in hand, and
        // they finish an opponent on 4.
        ObjectNode r = new PuzzleRunner().run(paidCostPuzzle(2, true, "activeplayer=p0", "activephase=MAIN2",
                "p0life=40", "p1life=4",
                "p0battlefield=Land's Edge;Mountain;Mountain;Mountain;Mountain;Mountain;Mountain",
                "p0hand=Mountain;Mountain;Mountain",
                "p0library=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain",
                "p1battlefield=Forest;Wall of Wood", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"), e -> { });
        assertTrue(r.get("players").get(1).get("lost").asBoolean(), r.toString());
    }

    @Test
    void wideBoardAttackKeepsEnoughBlockersBack() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // 40 Grizzly Bears against three Ogre Taskmasters (4/3, can't block) with the AI on 10 life. Deciding which
        // bears can attack used to predict the opponent's crack-back once per bear (minutes on 100-token boards); past
        // 16 creatures it now releases them in one group per opponent, halving a group that is too many. The AI
        // still attacks with most bears and keeps blockers back.
        String bears = String.join(";", java.util.Collections.nCopies(40, "Grizzly Bears"));
        long before = forge.ai.AiAttackController.NOT_NEEDED_PREDICTIONS.get();
        List<ObjectNode> events = puzzle("activeplayer=p0", "activephase=MAIN1", "p0life=10", "p1life=200",
                "p0battlefield=" + bears + ";Forest", "p0library=Forest;Forest;Forest;Forest;Forest;Forest",
                "p1battlefield=Ogre Taskmaster;Ogre Taskmaster;Ogre Taskmaster;Mountain",
                "p1library=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain");
        ObjectNode attack = events.stream().filter(e -> e.path("type").asText().equals("attack")
                && e.path("seat").asInt() == 0).findFirst().orElseThrow();
        int attackers = attack.path("attackers").size();
        assertTrue(attackers >= 30 && attackers <= 39, "attacked with " + attackers + " of 40 bears");
        long predictions = forge.ai.AiAttackController.NOT_NEEDED_PREDICTIONS.get() - before;
        assertTrue(predictions > 0 && predictions <= 2 * 8, predictions + " crack-back predictions");
    }

    @Test
    void tokenCapStopsScuteSwarmAtTheLimit() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // 8 Scute Swarms and 6 lands; the land drop makes 8 copies. With token_cap 20 the player stops at 20
        // permanents (8 + 7 lands + 5 copies); 0 turns the cap off.
        String scutes = String.join(";", java.util.Collections.nCopies(8, "Scute Swarm"));
        // The 8 landfall triggers resolve as one batch; applying static abilities once for the batch
        // (batch_statics_once) makes the same copies.
        for (int run = 0; run < 3; run++) {
            int cap = run == 2 ? 20 : 0;
            PuzzleRunner.Request req = new PuzzleRunner.Request();
            req.puzzleId = "tokencap";
            req.rules.tokenCap = cap;
            req.rules.batchStaticsOnce = run != 1;
            req.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40",
                    "p0battlefield=" + scutes + ";Forest;Forest;Forest;Forest;Forest;Forest", "p0hand=Forest",
                    "p0library=Forest;Forest;Forest;Forest;Forest;Forest",
                    "p1battlefield=Island", "p1library=Island;Island;Island;Island;Island;Island");
            List<ObjectNode> events = new ArrayList<>();
            new PuzzleRunner().run(req, events::add);
            long copies = events.stream().filter(e -> e.path("type").asText().equals("zone_change")
                    && e.path("card").path("card").asText().equals("Scute Swarm")
                    && e.path("to").asText().equals("Battlefield")).count();
            // the puzzle puts the first 8 onto the battlefield too
            assertEquals(cap == 0 ? 16 : 13, copies, "run " + run);
        }
    }

    @Test
    void bloodfireInfusionWipesTheirBoard() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Bloodfire Infusion sacrifices the enchanted creature for damage equal to its power to each creature. Craw
        // Wurm's 6 kills three Serra Angels; Forge's AI read the damage as 0 and never activated it.
        for (boolean on : new boolean[] {false, true}) {
            List<ObjectNode> events = new ArrayList<>();
            new PuzzleRunner().run(paidCostPuzzle(2, on, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                    "p0battlefield=Craw Wurm|Id:501;Bloodfire Infusion|AttachedTo:501;Mountain;Mountain",
                    "p0library=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain",
                    "p1battlefield=Plains;Serra Angel;Serra Angel;Serra Angel",
                    "p1library=Plains;Plains;Plains;Plains;Plains;Plains"), events::add);
            assertEquals(on, sacrificed(events, "Serra Angel"), "rule " + on);
        }
    }

    @Test
    void eyeOfYawgmothDigsWithADoomedCreature() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // A Craw Wurm is worth more than the best of six cards, so the AI keeps it; Bartered Cow (marked to be
        // sacrificed) is worth giving up for the best of three.
        List<ObjectNode> keep = new ArrayList<>();
        new PuzzleRunner().run(paidCostPuzzle(2, true, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Eye of Yawgmoth;Craw Wurm;Swamp;Swamp;Swamp",
                "p0library=Swamp;Swamp;Swamp;Swamp;Swamp;Swamp;Swamp;Swamp",
                "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"), keep::add);
        assertTrue(!sacrificed(keep, "Craw Wurm"), "the AI gave up Craw Wurm to dig");
        List<ObjectNode> dig = new ArrayList<>();
        new PuzzleRunner().run(paidCostPuzzle(2, true, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Eye of Yawgmoth;Bartered Cow;Swamp;Swamp;Swamp",
                "p0library=Swamp;Swamp;Swamp;Swamp;Swamp;Swamp;Swamp;Swamp",
                "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"), dig::add);
        assertTrue(sacrificed(dig, "Bartered Cow"), "the AI didn't dig with Bartered Cow");
    }

    static boolean cast(List<ObjectNode> events, String card) {
        return events.stream().anyMatch(e -> e.path("type").asText().equals("spell_cast")
                && e.path("source").path("card").asText().equals(card));
    }

    @Test
    void szerasSacrificesForManaToCastABiggerCreature() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Illuminor Szeras adds {B} equal to the sacrificed creature's mana value, 0 until the cost is paid, so the
        // payment code took it for an ability that adds nothing. Bartered Cow (mana value 4, made to be sacrificed)
        // and two Swamps pay for Sengir Vampire.
        for (boolean on : new boolean[] {false, true}) {
            List<ObjectNode> events = new ArrayList<>();
            new PuzzleRunner().run(paidCostPuzzle(2, on, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                    "p0battlefield=Illuminor Szeras;Bartered Cow;Swamp;Swamp", "p0hand=Sengir Vampire",
                    "p0library=Swamp;Swamp;Swamp;Swamp;Swamp;Swamp",
                    "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"), events::add);
            assertEquals(on, cast(events, "Sengir Vampire"), "rule " + on);
        }
    }

    @Test
    void priestOfYawgmothSacrificesAnArtifactForMana() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Priest of Yawgmoth: Jalum Tome's mana value 3 in {B}, with two Swamps, casts Sengir Vampire, worth more.
        List<ObjectNode> events = new ArrayList<>();
        new PuzzleRunner().run(paidCostPuzzle(2, true, "activeplayer=p0", "activephase=MAIN2", "p0life=40", "p1life=40",
                "p0battlefield=Priest of Yawgmoth;Jalum Tome;Swamp;Swamp", "p0hand=Sengir Vampire",
                "p0library=Swamp;Swamp;Swamp;Swamp;Swamp;Swamp",
                "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"), events::add);
        assertTrue(cast(events, "Sengir Vampire"), "Sengir Vampire wasn't cast");
        assertTrue(sacrificed(events, "Jalum Tome"), "Jalum Tome wasn't sacrificed");
    }

    @Test
    void identicalTokensAnswerBlockQuestionsOnce() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // 40 Saproling tokens facing three Hill Giants. Each "can this blocker block / kill / survive that
        // attacker" question used to be asked for every Saproling; past 16 blockers identical tokens are asked once.
        // The AI still blocks the same way: it chump-blocks only what it must.
        long[] asked = new long[2];
        int[] blocks = new int[2];
        for (int run = 0; run < 2; run++) {
            int n = run == 0 ? 12 : 40;
            String saps = String.join(";", java.util.Collections.nCopies(n, "T:g_1_1_saproling"));
            long before = forge.ai.AiBlockController.PAIR_QUESTIONS.get();
            List<ObjectNode> events = puzzle("activeplayer=p1", "activephase=MAIN1", "p0life=5", "p1life=40",
                    "p0battlefield=" + saps + ";Forest", "p0library=Forest;Forest;Forest;Forest;Forest;Forest",
                    "p1battlefield=Hill Giant;Hill Giant;Hill Giant;Mountain",
                    "p1library=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain");
            asked[run] = forge.ai.AiBlockController.PAIR_QUESTIONS.get() - before;
            ObjectNode block = events.stream().filter(e -> e.path("type").asText().equals("block")).findFirst().orElse(null);
            blocks[run] = block == null ? 0 : block.path("blocks").size();
            assertTrue(events.stream().noneMatch(e -> e.path("type").asText().equals("game_end")
                    && e.path("winner_seat").asInt(-1) == 1), "the AI died with " + n + " Saprolings");
        }
        // asked one by one, 40 tokens take over three times the questions of 12 (about 2,700 against 815)
        assertTrue(asked[1] <= asked[0] * 2, "questions: 12 tokens " + asked[0] + ", 40 tokens " + asked[1]);
    }

    @Test
    void wideChumpBlocksCheckDangerInGroups() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // 40 Goblin tokens attack an AI on 8 life with 40 Saprolings. Chump blocks used to re-check the danger after each
        // block (a full damage prediction); past 16 attackers it is checked once per group of blocks, and blocks past
        // the safe point are taken back. The AI still survives.
        String goblins = String.join(";", java.util.Collections.nCopies(40, "T:r_1_1_goblin"));
        String saps = String.join(";", java.util.Collections.nCopies(40, "T:g_1_1_saproling"));
        long before = forge.ai.AiBlockController.CHUMP_DANGER_CHECKS.get();
        List<ObjectNode> events = puzzle("activeplayer=p1", "activephase=MAIN1", "p0life=8", "p1life=40",
                "p0battlefield=" + saps + ";Forest", "p0library=Forest;Forest;Forest;Forest;Forest;Forest",
                "p1battlefield=" + goblins + ";Mountain",
                "p1library=Mountain;Mountain;Mountain;Mountain;Mountain;Mountain");
        long checks = forge.ai.AiBlockController.CHUMP_DANGER_CHECKS.get() - before;
        assertTrue(events.stream().noneMatch(e -> e.path("type").asText().equals("game_end")
                && e.path("winner_seat").asInt(-1) == 1), "the AI died");
        assertTrue(checks > 0 && checks <= 40, checks + " danger checks");
    }
}
