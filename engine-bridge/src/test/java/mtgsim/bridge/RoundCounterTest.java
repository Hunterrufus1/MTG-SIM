package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;

class RoundCounterTest {
    @Test
    void fourPlayersFullRotation() {
        RoundCounter rc = new RoundCounter(4, 0);
        assertEquals(1, rc.onTurnBegan(0));
        assertEquals(1, rc.onTurnBegan(1));
        assertEquals(1, rc.onTurnBegan(2));
        assertEquals(1, rc.onTurnBegan(3));
        assertEquals(2, rc.onTurnBegan(0));
    }

    @Test
    void startingSeatNotZero() {
        RoundCounter rc = new RoundCounter(4, 2);
        assertEquals(1, rc.onTurnBegan(2));
        assertEquals(1, rc.onTurnBegan(3));
        assertEquals(1, rc.onTurnBegan(0));
        assertEquals(1, rc.onTurnBegan(1));
        assertEquals(2, rc.onTurnBegan(2));
    }

    @Test
    void extraTurnStaysInRound() {
        RoundCounter rc = new RoundCounter(2, 0);
        rc.onTurnBegan(0);
        assertEquals(1, rc.onTurnBegan(1));
        assertEquals(1, rc.onTurnBegan(1)); // extra turn
        assertEquals(2, rc.onTurnBegan(0));
        assertEquals(2, rc.onTurnBegan(0)); // extra turn for the starting player
    }

    @Test
    void startingPlayerEliminated() {
        RoundCounter rc = new RoundCounter(4, 0);
        for (int s = 0; s < 4; s++) {
            rc.onTurnBegan(s);
        }
        // seat 0 is out: rounds now start with seat 1
        assertEquals(2, rc.onTurnBegan(1));
        assertEquals(2, rc.onTurnBegan(2));
        assertEquals(2, rc.onTurnBegan(3));
        assertEquals(3, rc.onTurnBegan(1));
    }

    @Test
    void rejectsBadSeats() {
        assertThrows(IllegalArgumentException.class, () -> new RoundCounter(4, 4));
    }
}
