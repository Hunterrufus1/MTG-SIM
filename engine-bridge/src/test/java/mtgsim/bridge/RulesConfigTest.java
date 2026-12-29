package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.ObjectMapper;

class RulesConfigTest {
    private final ObjectMapper json = new ObjectMapper();

    @Test
    void defaultsAreStandardCommander() throws Exception {
        RulesConfig r = json.readValue("{}", RulesConfig.class);
        assertEquals(40, r.startingLife);
        assertEquals(21, r.commanderDamage);
        assertNull(r.firstMulliganFree);
        assertEquals(25, r.turnCap);
        assertEquals(45, r.maxActionSeconds);
        // the AI gives up on a slow decision before the game counts as stuck
        assertTrue(r.aiTimeoutSeconds < r.maxActionSeconds);
        r.validate();
    }

    @Test
    void parsesSnakeCase() throws Exception {
        RulesConfig r = json.readValue(
                "{\"starting_life\":20,\"commander_damage\":0,\"first_mulligan_free\":false,\"turn_cap\":0,\"extra\":1}",
                RulesConfig.class);
        assertEquals(20, r.startingLife);
        assertEquals(0, r.commanderDamage);
        assertEquals(Boolean.FALSE, r.firstMulliganFree);
        assertEquals(0, r.turnCap);
        r.validate();
    }

    @Test
    void rejectsNonsense() {
        RulesConfig r = new RulesConfig();
        r.startingLife = 0;
        assertThrows(IllegalArgumentException.class, r::validate);
        RulesConfig r2 = new RulesConfig();
        r2.turnCap = 1;
        IllegalArgumentException e = assertThrows(IllegalArgumentException.class, r2::validate);
        assertTrue(e.getMessage().contains("turn_cap"));
    }

    @Test
    void crashDescriptionNamesWhereItHappened() {
        Exception e = new RuntimeException("wrapped", new NullPointerException("card is null"));
        String d = GameRunner.describe(e);
        assertTrue(d.startsWith("java.lang.NullPointerException: card is null at "), d);
        assertTrue(d.contains("crashDescriptionNamesWhereItHappened"), d);
    }
}
