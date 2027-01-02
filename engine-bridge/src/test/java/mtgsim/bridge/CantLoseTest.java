package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.util.ArrayList;
import java.util.List;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

/**
 * What the AI removes first: a "can't lose" card when its controller would otherwise have lost (Forge patch 0045). Needs
 * Forge's assets (skipped otherwise).
 */
class CantLoseTest {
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

    /** The cards of seat 1 that left the battlefield on seat 0's turn, after seat 0 had one removal spell. */
    static List<String> removed(java.util.function.Consumer<RulesConfig> rules, String lands, String spell, int life,
            String theirs) throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "cantlose";
        req.players = 2;
        req.seed = 1;
        rules.accept(req.rules);
        req.state = List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40",
                "p1life=" + life, "p0battlefield=" + lands, "p0hand=" + spell, "p0library=Plains;Plains;Plains",
                "p1battlefield=" + theirs, "p1library=Plains;Plains;Plains");
        List<String> out = new ArrayList<>();
        new PuzzleRunner().run(req, (ObjectNode e) -> {
            JsonNode card = e.path("card");
            if (e.path("type").asText().equals("zone_change") && e.path("from").asText().equals("Battlefield")
                    && card.path("owner").asInt() == 1 && e.path("active").asInt() == 0) {
                out.add(card.path("card").asText());
            }
        });
        return out;
    }

    private static List<String> doomBlade(boolean on, int life, String theirs) throws Exception {
        return removed(r -> r.aiAltWins = on, "Swamp;Swamp", "Doom Blade", life, theirs);
    }

    @Test
    void theCardKeepingADeadPlayerInTheGameGoesFirst() throws Exception {
        String theirs = "Platinum Angel;Baneslayer Angel";
        assertEquals("Baneslayer Angel", doomBlade(false, -5, theirs).get(0));
        assertEquals("Platinum Angel", doomBlade(true, -5, theirs).get(0));
    }

    @Test
    void aHealthyPlayersBestCreatureStillGoesFirst() throws Exception {
        assertEquals(List.of("Baneslayer Angel"), doomBlade(true, 40, "Platinum Angel;Baneslayer Angel"));
    }

    @Test
    void oneOfTwoCantLoseCardsIsNotAKill() throws Exception {
        assertEquals(List.of("Baneslayer Angel"),
                doomBlade(true, -5, "Platinum Angel;Herald of Eternal Dawn;Baneslayer Angel"));
    }
}
