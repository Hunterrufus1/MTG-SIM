package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.util.List;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.JsonNode;

/**
 * Lifelink gains life as part of the damage (CR 702.15), so a player is only checked for 0 life after both. Needs
 * Forge's assets (skipped otherwise).
 */
class LifelinkTest {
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

    /** Plays the state for the given number of turns and returns seat 0's result. */
    private static JsonNode seat0(int players, int turns, String... state) throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "lifelink";
        req.players = players;
        req.commander = true;
        req.seed = 1;
        req.turns = turns;
        req.state = List.of(state);
        return new PuzzleRunner().run(req, e -> { }).path("players").get(0);
    }

    /** Seat 0 defends with one creature it has to block with. */
    private static JsonNode defend(int life, String mine, String attackers) throws Exception {
        return seat0(2, 0, "activeplayer=p1", "activephase=COMBAT_DECLARE_ATTACKERS", "p0life=" + life, "p1life=40",
                "p0battlefield=" + mine, "p0library=Forest;Forest;Forest",
                "p1battlefield=" + attackers, "p1library=Swamp;Swamp;Swamp");
    }

    private static void survives(int life, JsonNode seat) {
        assertFalse(seat.path("lost").asBoolean(), seat.toString());
        assertEquals(life, seat.path("life").asInt(), seat.toString());
    }

    private static void dies(JsonNode seat) {
        assertTrue(seat.path("lost").asBoolean(), seat.toString());
        assertEquals("LifeReachedZero", seat.path("loss").asText());
    }

    private static final String TWO_GIANTS = "Hill Giant|Attacking;Hill Giant|Attacking";
    /** 5/5 lifelink. */
    private static final String SUNSTRIKER = "Ajani's Sunstriker|Counters:P1P1=3";

    @Test
    void lifelinkInTheSameCombatDamageSavesAPlayer() throws Exception {
        // 2 life, 3 damage unblocked, 5 from the lifelink blocker
        survives(4, defend(2, SUNSTRIKER, TWO_GIANTS));
        // lifelink given by another card
        survives(5, defend(2, "Whip of Erebos;Craw Wurm", TWO_GIANTS));
        // the blocker dies in the same damage, and tramples over
        survives(5, defend(2, SUNSTRIKER, "Colossal Dreadmaw|Attacking|Counters:P1P1=1"));
    }

    @Test
    void lifelinkSavesAPlayerInAFourPlayerGame() throws Exception {
        // both Juggernauts must attack, and the Blazing Archons keep them off seats 2 and 3: 2 life - 5 + 5
        survives(2, seat0(4, 0, "activeplayer=p1", "activephase=MAIN1", "p0life=2", "p1life=40", "p2life=40",
                "p3life=40", "p0battlefield=" + SUNSTRIKER, "p0library=Forest;Forest;Forest",
                "p1battlefield=Juggernaut;Juggernaut", "p1library=Swamp;Swamp;Swamp", "p2battlefield=Blazing Archon",
                "p2library=Plains;Plains;Plains", "p3battlefield=Blazing Archon", "p3library=Plains;Plains;Plains"));
        // the same attack without lifelink
        dies(seat0(4, 0, "activeplayer=p1", "activephase=MAIN1", "p0life=2", "p1life=40", "p2life=40",
                "p3life=40", "p0battlefield=Craw Wurm", "p0library=Forest;Forest;Forest",
                "p1battlefield=Juggernaut;Juggernaut", "p1library=Swamp;Swamp;Swamp", "p2battlefield=Blazing Archon",
                "p2library=Plains;Plains;Plains", "p3battlefield=Blazing Archon", "p3library=Plains;Plains;Plains"));
    }

    @Test
    void lifelinkSavesAPlayerFromNoncombatDamage() throws Exception {
        // Juzam Djinn deals 1 to its controller in their upkeep
        String[] state = {"activeplayer=p1", "activephase=END_OF_TURN", "p0life=1", "p1life=40",
            "p0battlefield=Juzám Djinn", "p0library=Forest;Forest;Forest", "p1library=Swamp;Swamp;Swamp"};
        dies(seat0(2, 1, state));
        state[4] = "p0battlefield=Juzám Djinn;Whip of Erebos";
        // 1 life - 1 + 1, then 5 more from the Djinn's own attack that turn
        survives(6, seat0(2, 1, state));
    }

    @Test
    void lifelinkThatIsNotEnoughDoesNotSave() throws Exception {
        // 1 life + 2 - 3
        dies(defend(1, "Ajani's Sunstriker", TWO_GIANTS));
    }

    @Test
    void lossesTheRulesDoNotLetLifelinkStop() throws Exception {
        // first strike damage comes in an earlier step (CR 510.4), and the player loses before regular damage
        dies(defend(2, SUNSTRIKER, "Hill Giant|Attacking;White Knight|Attacking"));
        // Spirit Link is a trigger, not lifelink: it would resolve after the player has lost (CR 704.3)
        dies(defend(2, "Craw Wurm|Id:5;Spirit Link|AttachedTo:5", TWO_GIANTS));
    }
}
