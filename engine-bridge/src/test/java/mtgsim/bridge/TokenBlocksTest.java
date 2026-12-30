package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

/**
 * Spare tokens block when the damage they stop is worth more than they are (Forge patch 0042, rule ai_token_blocks),
 * and one attacker that can't be gang-blocked no longer cancels the other gang blocks (patch 0041). Needs Forge's
 * assets (skipped otherwise).
 */
class TokenBlocksTest {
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

    private static final String SAPROLING = "T:g_1_1_saproling";
    private static final String ZOMBIE = "T:b_2_2_zombie";

    private static String times(int n, String card) {
        return String.join(";", Collections.nCopies(n, card));
    }

    /** Each block seat 0 made, as "blocker > attacker". */
    private static List<String> blocks(boolean on, int players, long seed, String... state) throws Exception {
        assumeTrue(ready, "MTGSIM_FORGE_ASSETS not set");
        PuzzleRunner.Request req = new PuzzleRunner.Request();
        req.puzzleId = "tokenblocks";
        req.players = players;
        req.seed = seed;
        req.rules.aiTokenBlocks = on;
        req.state = List.of(state);
        List<ObjectNode> events = new ArrayList<>();
        new PuzzleRunner().run(req, events::add);
        assertTrue(events.stream().anyMatch(e -> e.path("type").asText().equals("attack")
                && e.path("attackers").size() > 0), "nothing attacked");
        List<String> out = new ArrayList<>();
        for (ObjectNode e : events) {
            if (e.path("type").asText().equals("block") && e.path("seat").asInt() == 0) {
                for (JsonNode b : e.path("blocks")) {
                    out.add(b.path("blocker").path("card").asText() + " > " + b.path("attacker").path("card").asText());
                }
            }
        }
        return out;
    }

    /** Seat 1 attacks seat 0 with the given creatures. */
    private static List<String> attacked(boolean on, int life, String mine, String others, String... attackers)
            throws Exception {
        List<String> theirs = new ArrayList<>();
        for (String a : attackers) {
            theirs.add(a + "|Attacking");
        }
        return blocks(on, 2, 1, "activeplayer=p1", "activephase=COMBAT_DECLARE_ATTACKERS", "p0life=" + life, "p1life=40",
                "p0battlefield=" + mine, "p0library=Forest;Forest;Forest",
                "p1battlefield=" + String.join(";", theirs) + others, "p1library=Swamp;Swamp;Swamp");
    }

    @Test
    void aSpareTokenStopsABigAttackerAtHighLife() throws Exception {
        String mine = times(10, SAPROLING);
        assertEquals(List.of(), attacked(false, 40, mine, "", "Ancient Brontodon"));
        assertEquals(List.of("Saproling Token > Ancient Brontodon"), attacked(true, 40, mine, "", "Ancient Brontodon"));
    }

    @Test
    void aWideAttackIsBlockedNotJustTheLastLethalPoint() throws Exception {
        // John's game (KI-50): Forge blocks one cat, falls to 7 and calls that safe
        String mine = times(8, ZOMBIE) + ";" + times(4, "T:g_3_4_treefolk_reach");
        String[] cats = {"Roaming Throne|Counters:P1P1=3", "Ajani's Chosen|Counters:P1P1=3",
            "Leonin Vanguard|Counters:P1P1=5", "Leonin Elder|Counters:P1P1=4", "Trained Caracal|Counters:P1P1=3",
            "T:w_1_1_cat|Counters:P1P1=3", "T:w_1_1_cat|Counters:P1P1=3", "T:w_1_1_cat|Counters:P1P1=3"};
        assertEquals(1, attacked(false, 40, mine, ";Avacyn, Angel of Hope", cats).size());
        List<String> on = attacked(true, 40, mine, ";Avacyn, Angel of Hope", cats);
        assertTrue(on.size() >= 5, on.toString());
        assertTrue(on.stream().allMatch(b -> b.startsWith("Zombie")), "used a bigger token than it needed: " + on);
    }

    @Test
    void tokensWorthMoreThanTheDamageStayHome() throws Exception {
        // a 2/2 for 2 damage from an attacker it can't kill, at 40 life
        assertEquals(List.of(), attacked(true, 40, times(2, ZOMBIE), "",
                "Horned Turtle|Counters:P1P1=1"));
        // the same attack matters at 10 life
        assertEquals(1, attacked(true, 10, times(2, ZOMBIE), "", "Horned Turtle|Counters:P1P1=1").size());
    }

    @Test
    void noTokensAreWastedOnATrampler() throws Exception {
        assertEquals(List.of(), attacked(true, 40, times(10, SAPROLING), "", "Colossal Dreadmaw"));
    }

    @Test
    void tokensWithAbilitiesAreKept() throws Exception {
        // an Eldrazi Spawn is a mana, not a spare body
        assertEquals(List.of(), attacked(true, 40, times(3, "T:c_0_1_eldrazi_spawn_sac"), "", "Ancient Brontodon"));
    }

    @Test
    void cardsAreNotChumpBlockers() throws Exception {
        assertEquals(List.of(), attacked(true, 40, times(10, "Mons's Goblin Raiders"), "", "Ancient Brontodon"));
    }

    @Test
    void tokensAreKeptForABiggerAttackerNextTurn() throws Exception {
        // Seat 1's Juggernaut must attack, and Blazing Archon keeps it off seat 2, whose turn comes before seat 0's.
        for (int brontodons : new int[] {0, 4}) {
            List<String> b = blocks(true, 3, 1, "activeplayer=p1", "activephase=MAIN1", "p0life=40", "p1life=40",
                    "p2life=40", "p0battlefield=" + times(2, SAPROLING), "p0library=Forest;Forest;Forest",
                    "p1battlefield=Juggernaut", "p1library=Swamp;Swamp;Swamp",
                    "p2battlefield=Blazing Archon" + (brontodons == 0 ? "" : ";" + times(brontodons, "Ancient Brontodon")),
                    "p2library=Plains;Plains;Plains");
            assertEquals(brontodons == 0 ? 1 : 0, b.size(), brontodons + " Brontodons waiting: " + b);
        }
    }

    @Test
    void aFlierDoesNotCancelTheGangBlockBehindIt() throws Exception {
        // the double block is a random trade, so look for it over a few seeds; before, it never happened
        int doubled = 0;
        for (long seed = 1; seed <= 12; seed++) {
            List<String> b = blocks(true, 2, seed, "activeplayer=p1", "activephase=COMBAT_DECLARE_ATTACKERS",
                    "p0life=40", "p1life=40", "p0battlefield=" + times(3, "Grizzly Bears"), "p0library=Forest;Forest",
                    "p1battlefield=Air Elemental|Attacking;Axebane Beast|Attacking", "p1library=Swamp;Swamp");
            if (b.size() > 1) {
                doubled++;
            }
        }
        assertTrue(doubled > 0, "never double-blocked Axebane Beast");
    }
}
