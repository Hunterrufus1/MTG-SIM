package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.lang.management.ManagementFactory;
import java.util.List;

import javax.management.ObjectName;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/** A finished game must leave memory: an engine plays hundreds of them in a long run (KI-F50). */
class MemoryLeakTest {
    private static boolean ready;

    @BeforeAll
    static void init() {
        String assets = System.getProperty("mtgsim.forge.assets");
        ready = assets != null && !assets.isEmpty() && !assets.startsWith("${");
        if (ready) {
            System.setProperty("java.awt.headless", "true");
            EngineTest.init(); // starts Forge; its decks need it too
        }
    }

    /** How many objects of a class are in memory (the histogram collects garbage first). */
    static long inMemory(String className) throws Exception {
        String histogram = (String) ManagementFactory.getPlatformMBeanServer().invoke(
                new ObjectName("com.sun.management:type=DiagnosticCommand"), "gcClassHistogram",
                new Object[] {new String[0]}, new String[] {String[].class.getName()});
        return histogram.lines().map(l -> l.trim().split("\\s+"))
                .filter(c -> c.length >= 4 && c[3].equals(className)).mapToLong(c -> Long.parseLong(c[1])).sum();
    }

    /** One game that filled the heap used to stay there, and every later game on the engine crashed at its start. */
    @Test
    void aFinishedGameLeavesMemory() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        long before = inMemory("forge.game.Game");
        new GameRunner().run(EngineTest.duel(11), e -> { });
        assertEquals(before, inMemory("forge.game.Game"), "the finished game is still in memory");
    }

    /**
     * Each time Doubling Season doubles tokens, it remembers the board. Those boards used to hold on to each other, so
     * 24 landfall triggers kept 24 copies of every permanent, and a big board ran out of memory (Forge patch 0047).
     */
    @Test
    void aTokenDoublerDoesNotKeepEveryEarlierBoard() throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "doubler";
        req.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40",
                "p0battlefield=Doubling Season;" + "Scute Swarm;".repeat(24) + "Forest;".repeat(5) + "Forest",
                "p0hand=Forest", "p0library=Forest;Forest;Forest", "p1library=Forest;Forest;Forest");
        long[] seen = new long[2]; // Scute Swarms that entered, cards in memory once the last ones did
        new PuzzleRunner().run(req, e -> {
            if (e.path("type").asText().equals("zone_change") && e.path("to").asText().equals("Battlefield")
                    && e.path("card").path("card").asText().equals("Scute Swarm") && ++seen[0] == 72) {
                try {
                    seen[1] = inMemory("forge.game.card.Card");
                } catch (Exception ex) {
                    throw new IllegalStateException(ex);
                }
            }
        });
        assertTrue(seen[0] >= 48, "only " + seen[0] + " Scute Swarms entered");
        assertTrue(seen[1] > 0 && seen[1] < 1000, seen[1] + " cards in memory on a board of about 80");
    }
}
