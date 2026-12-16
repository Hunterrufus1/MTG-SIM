package mtgsim.bridge;

import java.lang.management.ManagementFactory;

/**
 * The CPU time this engine process has used. The game limits count it instead of wall-clock time, so a game is
 * judged by the work it took, not by how busy the computer was: with many engines on a few cores a turn can take
 * twice as long on the clock while doing the same work. Each engine plays one game at a time, so the process's CPU
 * time is that game's (its AI threads and garbage collection included). Falls back to the wall clock where the JVM
 * can't tell.
 */
final class CpuClock {
    private static final com.sun.management.OperatingSystemMXBean OS = bean();

    private CpuClock() {}

    private static com.sun.management.OperatingSystemMXBean bean() {
        try {
            if (ManagementFactory.getOperatingSystemMXBean() instanceof com.sun.management.OperatingSystemMXBean os
                    && os.getProcessCpuTime() >= 0) {
                return os;
            }
        } catch (RuntimeException | LinkageError e) {
            // not HotSpot, or not allowed: use the wall clock
        }
        return null;
    }

    /** Nanoseconds of CPU time used by this process so far, or the wall clock if that isn't available. */
    static long nanos() {
        if (OS != null) {
            long t = OS.getProcessCpuTime();
            if (t >= 0) {
                return t;
            }
        }
        return System.nanoTime();
    }

    static boolean measuresCpu() {
        return OS != null;
    }
}
