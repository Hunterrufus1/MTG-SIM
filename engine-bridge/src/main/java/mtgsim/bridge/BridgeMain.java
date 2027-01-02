package mtgsim.bridge;

import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.node.ObjectNode;

import forge.MulliganDefs;
import forge.StaticData;
import forge.gui.GuiBase;
import forge.model.FModel;

/**
 * JSON-lines protocol over stdin/stdout. One request per line, one game at a time.
 *
 * <pre>
 * -> {"cmd":"run_game","game_id":"g1","decks":[...],"seat_order":[0,1,2,3],"rules":{...},"seed":1,
 *     "ai_profile":["Default",...],"events":true}
 * <- {"type":"event","game_id":"g1","event":{GameEvent}}   (only when "events" is true)
 * <- {"type":"result",...}
 * -> {"cmd":"run_puzzle","puzzle_id":"p1","players":2,"state":["p0life=20",...],"turns":0,"seed":1}
 * <- {"type":"puzzle_result",...}
 * -> {"cmd":"ping"}   <- {"type":"pong"}
 * -> {"cmd":"quit"}
 * </pre>
 *
 * Forge prints freely to System.out, so stdout is reserved for protocol lines and everything else
 * goes to stderr.
 */
public final class BridgeMain {
    public static final String PROTOCOL_VERSION = "1";

    private static final ObjectMapper JSON = new ObjectMapper()
            .configure(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, false);
    private static final ObjectMapper REQUEST_JSON = new ObjectMapper()
            .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
            .configure(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, false);

    private static PrintStream out;

    public static void main(String[] args) throws Exception {
        out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, StandardCharsets.UTF_8);
        System.setOut(System.err);
        System.setProperty("java.awt.headless", "true");

        String assets = System.getProperty("mtgsim.forge.assets", System.getenv("MTGSIM_FORGE_ASSETS"));
        if (assets == null || assets.isEmpty()) {
            fatal("set MTGSIM_FORGE_ASSETS (or -Dmtgsim.forge.assets) to Forge's forge-gui folder");
            return;
        }
        long t0 = System.nanoTime();
        initForge(assets);
        GameRunner runner = new GameRunner();

        ObjectNode ready = JSON.createObjectNode();
        ready.put("type", "ready");
        ready.put("protocol", PROTOCOL_VERSION);
        ready.put("engine_version", engineVersion());
        ready.put("init_ms", (System.nanoTime() - t0) / 1_000_000);
        send(ready);

        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String line;
        while ((line = in.readLine()) != null) {
            if (line.isBlank()) {
                continue;
            }
            JsonNode msg;
            try {
                msg = JSON.readTree(line);
            } catch (Exception e) {
                error(null, "bad JSON: " + e.getMessage());
                continue;
            }
            String cmd = msg.path("cmd").asText("");
            switch (cmd) {
                case "ping" -> {
                    ObjectNode pong = JSON.createObjectNode();
                    pong.put("type", "pong");
                    send(pong);
                }
                case "quit" -> {
                    return;
                }
                case "run_game" -> {
                    String gameId = msg.path("game_id").asText("");
                    try {
                        GameRunner.Request req = REQUEST_JSON.treeToValue(msg, GameRunner.Request.class);
                        boolean stream = msg.path("events").asBoolean(true);
                        ObjectNode result = runner.run(req, ev -> {
                            if (stream) {
                                ObjectNode wrap = JSON.createObjectNode();
                                wrap.put("type", "event");
                                wrap.put("game_id", gameId);
                                wrap.set("event", ev);
                                send(wrap);
                            }
                        });
                        String restart = EngineHealth.restartReason(runner.isUnhealthy(), EngineHealth.heapHeld());
                        if (restart != null) {
                            result.put("restart", restart); // the client starts a fresh engine for the next game
                        }
                        send(result);
                    } catch (Exception e) {
                        e.printStackTrace();
                        error(gameId, e.getMessage() == null ? e.toString() : e.getMessage(), badRequest(e));
                    }
                    if (runner.isUnhealthy()) {
                        System.err.println("mtgsim: a game thread is stuck; exiting so the client starts a new engine");
                        System.exit(3);
                    }
                }
                case "run_puzzle" -> {
                    String puzzleId = msg.path("puzzle_id").asText("");
                    try {
                        PuzzleRunner.Request req = REQUEST_JSON.treeToValue(msg, PuzzleRunner.Request.class);
                        boolean stream = msg.path("events").asBoolean(false);
                        send(new PuzzleRunner().run(req, ev -> {
                            if (stream) {
                                ObjectNode wrap = JSON.createObjectNode();
                                wrap.put("type", "event");
                                wrap.put("puzzle_id", puzzleId);
                                wrap.set("event", ev);
                                send(wrap);
                            }
                        }));
                    } catch (Exception e) {
                        e.printStackTrace();
                        error(puzzleId, e.getMessage() == null ? e.toString() : e.getMessage());
                    }
                }
                default -> error(null, "unknown cmd: " + cmd);
            }
        }
    }

    static void initForge(String assetsDir) {
        GuiBase.setInterface(new HeadlessGui(assetsDir));
        FModel.initialize(null, null);
        // tap, untap and produce-mana replacements are looked for only on the battlefield and in the command
        // zone, where every such card works from (patch 0014, see docs/forge-notes.md)
        forge.game.replacement.ReplacementHandler.setTapScansInPlayOnly(true);
        StaticData.instance().setMulliganRule(MulliganDefs.MulliganRule.London);
    }

    static String engineVersion() {
        String v = BridgeMain.class.getPackage().getImplementationVersion();
        return "forge-" + forge.util.BuildInfo.getVersionString() + "+bridge-" + (v == null ? "dev" : v);
    }

    private static synchronized void send(JsonNode n) {
        try {
            out.println(JSON.writeValueAsString(n));
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    /** Whether a game failed because of what was asked for (an unknown card, bad rules): it would fail again. */
    static boolean badRequest(Exception e) {
        return e instanceof IllegalArgumentException || e.getCause() instanceof IllegalArgumentException
                || e instanceof com.fasterxml.jackson.core.JsonProcessingException;
    }

    private static void error(String gameId, String message) {
        error(gameId, message, false);
    }

    private static void error(String gameId, String message, boolean badRequest) {
        ObjectNode n = JSON.createObjectNode();
        n.put("type", "error");
        if (gameId != null) {
            n.put("game_id", gameId);
        }
        n.put("message", message);
        if (badRequest) {
            n.put("bad_request", true);
        }
        send(n);
    }

    private static void fatal(String message) {
        ObjectNode n = JSON.createObjectNode();
        n.put("type", "fatal");
        n.put("message", message);
        send(n);
    }
}
