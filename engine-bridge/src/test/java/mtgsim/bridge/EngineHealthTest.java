package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.concurrent.ExecutionException;

import org.junit.jupiter.api.Test;

class EngineHealthTest {
    @Test
    void asksForAFreshEngineWhenMemoryFillsUpOrAThreadIsStuck() {
        assertNull(EngineHealth.restartReason(false, 0.12));
        assertEquals("memory is 81% full", EngineHealth.restartReason(false, 0.81));
        assertEquals("a game thread is stuck", EngineHealth.restartReason(true, 0.12));
    }

    @Test
    void onlyErrorsInTheRequestAreBadRequests() {
        assertTrue(BridgeMain.badRequest(new IllegalArgumentException("turn_cap")));
        assertTrue(BridgeMain.badRequest(new ExecutionException(new IllegalArgumentException("unknown card"))));
        assertFalse(BridgeMain.badRequest(new ExecutionException(new OutOfMemoryError("Java heap space"))));
    }
}
