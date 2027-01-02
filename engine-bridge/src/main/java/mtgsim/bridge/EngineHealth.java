package mtgsim.bridge;

import java.lang.management.ManagementFactory;
import java.lang.management.MemoryPoolMXBean;
import java.lang.management.MemoryType;
import java.lang.management.MemoryUsage;

/**
 * Whether this engine should be replaced by a fresh one before the next game. One engine plays hundreds of games in
 * a long run; if memory builds up, games first slow down and then every one of them crashes (KI-F50).
 */
final class EngineHealth {
    /** Replace the engine when what survives garbage collection fills this share of the heap. A new one uses about 10%. */
    static final double FULL = 0.5;

    private EngineHealth() {}

    /** The memory still in use after the last full garbage collection, as a share of the heap (0: none ran yet). */
    static double heapHeld() {
        double held = 0;
        for (MemoryPoolMXBean pool : ManagementFactory.getMemoryPoolMXBeans()) {
            MemoryUsage after = pool.getType() == MemoryType.HEAP ? pool.getCollectionUsage() : null;
            // the long-lived pool is the one that fills up; the others are emptied by every collection
            if (after != null && after.getMax() > 0 && pool.getName().contains("Old Gen")) {
                held = Math.max(held, (double) after.getUsed() / after.getMax());
            }
        }
        return held;
    }

    /** Why the engine should be replaced, or null when it is fine. */
    static String restartReason(boolean stuck, double heapHeld) {
        if (stuck) {
            return "a game thread is stuck";
        }
        return heapHeld > FULL ? "memory is " + Math.round(100 * heapHeld) + "% full" : null;
    }
}
