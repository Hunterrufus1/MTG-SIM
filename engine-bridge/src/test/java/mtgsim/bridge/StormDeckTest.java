package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

import forge.ai.AiProps;
import forge.deck.Deck;
import forge.game.Game;
import forge.game.GameEndReason;
import forge.game.GameRules;
import forge.game.GameState;
import forge.game.GameType;
import forge.game.Match;
import forge.game.event.GameEventPlayerPriority;
import forge.game.event.GameEventTurnBegan;
import forge.game.player.RegisteredPlayer;
import forge.player.GamePlayerUtil;

/**
 * Plays from John's Ral, Monsoon Mage storm deck that the AI got wrong (Forge patches 0035 and 0038). Plays puzzles, so it needs
 * Forge's assets (skipped otherwise).
 */
class StormDeckTest {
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

    static List<ObjectNode> lastEvents = List.of();

    static ObjectNode play(long seed, String... state) throws Exception {
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "storm-deck";
        req.commander = true;
        req.turns = 0;
        req.seed = seed;
        req.state = List.of(state);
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

    static boolean cast(String card) {
        return lastEvents.stream().anyMatch(e -> e.path("type").asText().equals("spell_cast")
                && e.path("source").path("card").asText().equals(card));
    }

    static List<String> casts() {
        List<String> out = new ArrayList<>();
        for (ObjectNode e : lastEvents) {
            String t = e.path("type").asText();
            if (t.equals("spell_cast") || t.equals("ability_activated") || t.equals("zone_change")) {
                out.add(t + ":" + e.path("source").path("card").asText() + e.path("card").path("card").asText() + "->" + e.path("to").asText());
            }
        }
        return out;
    }

    static List<String> activations(String card) {
        List<String> out = new ArrayList<>();
        for (ObjectNode e : lastEvents) {
            if (e.path("type").asText().equals("ability_activated") && e.path("source").path("card").asText().equals(card)) {
                out.add(e.path("text").asText());
            }
        }
        return out;
    }

    /** Loyalty Ral, Leyline Prodigy had each time it entered the battlefield. */
    static List<Integer> prodigyEntries() {
        List<Integer> out = new ArrayList<>();
        ObjectNode stats = null;
        for (ObjectNode e : lastEvents) {
            boolean prodigy = e.path("card").path("card").asText().equals("Ral, Leyline Prodigy");
            if (prodigy && e.path("type").asText().equals("card_stats")) {
                stats = e;
            }
            if (prodigy && e.path("type").asText().equals("zone_change") && e.path("to").asText().equals("Battlefield")) {
                out.add(stats == null ? 0 : stats.path("counters").path("Loyalty").asInt());
            }
        }
        return out;
    }

    static final String[] OPPONENT = {"p1life=40", "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest"};

    static String[] state(String... lines) {
        List<String> out = new ArrayList<>(List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40"));
        out.addAll(List.of(lines));
        out.addAll(List.of(OPPONENT));
        return out.toArray(new String[0]);
    }

    @Test
    void ralStaysAMageAfterOneSpell() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // One spell this turn: a won flip would make a planeswalker with 3 loyalty, which the opponents' attacks kill
        // and which then costs the commander tax again. The AI keeps the creature and its cost reduction.
        for (long seed = 1; seed <= 6; seed++) {
            ObjectNode r = play(seed, state("p0battlefield=Ral, Monsoon Mage|IsCommander;Island;Island",
                    "p0hand=Sleight of Hand", "p0library=Island;Island;Island;Island;Island;Island"));
            assertTrue(cast("Sleight of Hand"), "the AI did not cast it: " + r);
            assertTrue(prodigyEntries().isEmpty(), "seed " + seed + ": Ral transformed after one spell: " + r);
            assertTrue(zone(r, 0, "battlefield").contains("Ral, Monsoon Mage"), r.toString());
        }
    }

    @Test
    void ralTransformsOnABigTurn() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Six cheap spells: once three or more are cast, a won flip makes a planeswalker with 5+ loyalty.
        boolean transformed = false;
        for (long seed = 1; seed <= 6; seed++) {
            play(seed, state("p0battlefield=Ral, Monsoon Mage|IsCommander;Island;Island;Island;Island;Island;Island;Mountain;Mountain",
                    "p0hand=Sleight of Hand;Opt;Preordain;Ponder;Lava Dart;Thrill of Possibility",
                    "p0library=Island;Island;Island;Island;Island;Island;Island;Island;Island;Island"));
            for (int loyalty : prodigyEntries()) {
                assertTrue(loyalty >= 5, "seed " + seed + ": Ral transformed with " + loyalty + " loyalty");
                transformed = true;
            }
        }
        assertTrue(transformed, "Ral never transformed on a six-spell turn: " + casts());
    }

    @Test
    void prodigyUsesItsPlusAbility() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Forge's AI never judged the +1 ("instant and sorcery spells cost {1} less until your next turn").
        play(1, state("p0battlefield=Ral, Monsoon Mage|IsCommander|Transformed|Counters:LOYALTY=4;Island;Island",
                "p0hand=Island", "p0library=Island;Island;Island;Island;Island;Island"));
        assertTrue(activations("Ral, Leyline Prodigy").stream().anyMatch(t -> t.startsWith("+1")),
                "activations: " + activations("Ral, Leyline Prodigy"));
    }

    @Test
    void discardToDrawSpellsAreCast() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // "You may discard a card (or sacrifice something). If you do, draw two cards." with a spare land in hand.
        for (String spell : List.of("Witch's Mark", "Vision of Love", "Highway Robbery")) {
            ObjectNode r = play(1, state("p0battlefield=Mountain;Mountain;Mountain", "p0hand=" + spell + ";Mountain;Mountain",
                    "p0library=Island;Island;Island;Island;Island;Island"));
            assertTrue(cast(spell), spell + " was not cast: " + r);
            assertTrue(zone(r, 0, "library").size() == 4, spell + " did not draw two: " + r);
        }
    }

    @Test
    void finaleOfPromiseRecastsGraveyardSpells() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // X=3 casts Lightning Bolt and Lava Spike again from the graveyard; the opponent is at 6.
        ObjectNode r = play(1, "activeplayer=p0", "activephase=MAIN1", "p0life=40",
                "p0battlefield=Mountain;Mountain;Mountain;Mountain;Mountain", "p0hand=Finale of Promise",
                "p0graveyard=Lightning Bolt;Lava Spike", "p0library=Island;Island;Island;Island;Island;Island",
                "p1life=6", "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        assertTrue(cast("Finale of Promise"), "Finale of Promise was not cast: " + r);
        assertTrue(r.get("players").get(1).get("lost").asBoolean(), "Bolt and Lava Spike again should kill: " + r);
    }

    @Test
    void mizzixsMasteryRecastsAGraveyardSpell() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // Mizzix's Mastery (flagged AI-unplayable in Forge's script) casts a copy of Lava Axe for the last 5 life.
        ObjectNode r = play(1, "activeplayer=p0", "activephase=MAIN1", "p0life=40",
                "p0battlefield=Mountain;Mountain;Mountain;Mountain", "p0hand=Mizzix's Mastery",
                "p0graveyard=Lava Axe", "p0library=Island;Island;Island;Island;Island;Island",
                "p1life=5", "p1battlefield=Forest", "p1library=Forest;Forest;Forest;Forest;Forest;Forest");
        assertTrue(cast("Mizzix's Mastery"), "Mizzix's Mastery was not cast: " + r);
        assertFalse(zone(r, 0, "graveyard").contains("Lava Axe"), r.toString());
        assertTrue(r.get("players").get(1).get("lost").asBoolean(), "the copied Lava Axe should kill: " + r);
    }

    /** Counts how often a player gets priority. */
    public static final class PriorityCounter {
        int count = 0;

        @com.google.common.eventbus.Subscribe
        public void receive(GameEventPlayerPriority e) {
            count++;
        }
    }

    @Test
    void aCastThatFailedIsNotTriedAgain() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        // The AI approves the card Flashback without a target, so the cast fails (patch 0038). It used to pick it again
        // up to 999 times in a row, getting priority back each time: a minute without a game action on a big board.
        GameRules rules = new GameRules(GameType.Puzzle);
        rules.setAppliedVariants(EnumSet.of(GameType.Puzzle));
        rules.setGamesPerMatch(1);
        String profile = GameRunner.derivedProfile("", "flaggedspells", AiProps.FLAGGED_SPELLS, "true");
        List<RegisteredPlayer> players = new ArrayList<>();
        for (int seat = 0; seat < 2; seat++) {
            RegisteredPlayer rp = new RegisteredPlayer(new Deck());
            rp.setStartingHand(0);
            rp.setPlayer(GamePlayerUtil.createAiPlayer("P" + seat, seat, profile));
            players.add(rp);
        }
        Match match = new Match(rules, players, "failed-cast");
        Game game = match.createGame();
        game.setNoGUIUser();
        GameState state = new GameState();
        state.parse(List.of(state("p0battlefield=Mountain;Mountain;Mountain;Mountain;Mountain", "p0hand=Flashback",
                "p0graveyard=Lava Axe;Lava Spike;Divination", "p0library=Island;Island;Island;Island;Island;Island")));
        PriorityCounter priority = new PriorityCounter();
        Thread t = new Thread(() -> match.startGame(game, () -> {
            state.applyToGame(game);
            game.subscribeToEvents(priority);
            // the first turn only
            game.subscribeToEvents(new Object() {
                @com.google.common.eventbus.Subscribe
                public void receive(GameEventTurnBegan e) {
                    game.setGameOver(GameEndReason.Draw);
                }
            });
        }), "Game failed cast");
        t.start();
        t.join(60_000);
        assertFalse(t.isAlive(), "the turn did not end");
        assertTrue(priority.count > 0 && priority.count < 100, "priority was given " + priority.count + " times in a turn");
    }
}
