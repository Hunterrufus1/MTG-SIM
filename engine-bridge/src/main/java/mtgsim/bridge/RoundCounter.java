package mtgsim.bridge;

/**
 * Counts rounds from turn starts. A round starts with the starting player's turn; when that player
 * has been eliminated, it starts with the first turn taken by a seat at or before the previous
 * active seat (counting from the starting seat). Extra turns stay in the same round.
 */
public final class RoundCounter {
    private final int seats;
    private final int startingSeat;
    private int round = 0;
    private int prevRel = -1;

    public RoundCounter(int seats, int startingSeat) {
        if (seats < 1 || startingSeat < 0 || startingSeat >= seats) {
            throw new IllegalArgumentException("bad seats/startingSeat");
        }
        this.seats = seats;
        this.startingSeat = startingSeat;
    }

    /** Records that {@code seat} began a turn and returns the round that turn belongs to. */
    public int onTurnBegan(int seat) {
        int rel = Math.floorMod(seat - startingSeat, seats);
        if (prevRel < 0 || rel < prevRel) {
            round++;
        }
        prevRel = rel;
        return round;
    }

    public int round() {
        return round;
    }
}
