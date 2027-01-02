package mtgsim.bridge;

import java.util.ArrayList;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.function.Consumer;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

import forge.StaticData;
import forge.ai.AiProfileUtil;
import forge.ai.AiProps;
import forge.deck.Deck;
import forge.deck.DeckSection;
import forge.game.Game;
import forge.game.GameEndReason;
import forge.game.GameOutcome;
import forge.game.GameRules;
import forge.game.GameType;
import forge.game.Match;
import forge.game.player.Player;
import forge.game.player.RegisteredPlayer;
import forge.player.GamePlayerUtil;
import forge.util.MyRandom;

/** Sets up and plays one AI-only Commander game from a run_game request. */
public final class GameRunner {
    /** The wall-clock limits are this many times the CPU-time limits (see CpuClock). */
    static final int WALL_BACKSTOP = 3;

    private static final ObjectMapper JSON = new ObjectMapper();

    /** One game thread, reused, so a hung game can be detected and the bridge restarted. */
    private final ExecutorService gameThread = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "Game mtgsim runner");
        t.setDaemon(true);
        return t;
    });

    /** Set when a game had to be abandoned; the bridge should exit so the pool starts a fresh one. */
    private volatile boolean unhealthy = false;

    public boolean isUnhealthy() {
        return unhealthy;
    }

    public static final class Request {
        public String gameId = "";
        public List<DeckSpec> decks = new ArrayList<>();
        /** Deck slot for each seat, in turn order. Seat 0 takes the first turn. */
        public List<Integer> seatOrder = new ArrayList<>();
        public RulesConfig rules = new RulesConfig();
        public long seed;
        /** Forge AI profile per seat (Default, Cautious, Reckless, Experimental, Hard, Hardest). */
        public List<String> aiProfile = new ArrayList<>();
    }

    /** Resolves a deck against Forge's card database; unknown cards are reported, not skipped. */
    static Deck toForgeDeck(DeckSpec spec, List<String> unknown) {
        Deck d = new Deck(spec.name);
        for (String c : spec.commanders) {
            String name = forgeName(c);
            if (name == null) {
                unknown.add(c);
            } else {
                d.getOrCreate(DeckSection.Commander).add(name, 1);
            }
        }
        for (DeckSpec.Entry e : spec.cards) {
            String name = forgeName(e.name);
            if (name == null) {
                unknown.add(e.name);
            } else {
                d.getMain().add(name, e.qty);
            }
        }
        return d;
    }

    /**
     * The name Forge knows a card by, or null. Scryfall (and so the decks) name every two-faced card
     * "Front // Back", but Forge uses that only for split cards; a transforming or modal double-faced
     * card is known by its front face.
     */
    static String forgeName(String name) {
        if (StaticData.instance().getCommonCards().getCard(name) != null) {
            return name;
        }
        int cut = name.indexOf(" // ");
        if (cut > 0) {
            String front = name.substring(0, cut);
            if (StaticData.instance().getCommonCards().getCard(front) != null) {
                return front;
            }
        }
        return null;
    }

    public ObjectNode run(Request req, Consumer<ObjectNode> events) throws Exception {
        req.rules.validate();
        int seats = req.seatOrder.size();
        if (seats != 2 && seats != 4) {
            throw new IllegalArgumentException("seat_order must list 2 or 4 deck slots");
        }
        for (int slot : req.seatOrder) {
            if (slot < 0 || slot >= req.decks.size()) {
                throw new IllegalArgumentException("seat_order refers to a missing deck slot: " + slot);
            }
        }
        for (DeckSpec d : req.decks) {
            d.forcedArchetype(); // rejects an unknown archetype before the game starts
            if (d.hints != null) {
                d.hints.validate();
            }
        }

        // The game thread owns the random stream; seed it there before anything draws from it.
        Future<ObjectNode> f = gameThread.submit(() -> play(req, events));
        try {
            return f.get((long) WALL_BACKSTOP * req.rules.maxSeconds + 30L, TimeUnit.SECONDS);
        } catch (TimeoutException e) {
            // play() enforces max_seconds itself; reaching here means the game thread is stuck.
            f.cancel(true);
            unhealthy = true;
            throw new IllegalStateException("game thread did not stop after max_seconds", e);
        } finally {
            forgetGame();
        }
    }

    /**
     * Lets go of the finished game. Forge's AI cache is global and is emptied only when an AI next plays, so it kept
     * the last game in memory while the next one started. After a game that had filled the heap that left no room, so
     * every later game crashed before its first turn (KI-F50).
     */
    static void forgetGame() {
        forge.ai.AiCache.clear();
    }

    private ObjectNode play(Request req, Consumer<ObjectNode> events) throws Exception {
        MyRandom.setRandom(new Random(req.seed));
        int seats = req.seatOrder.size();

        List<String> unknown = new ArrayList<>();
        List<Deck> forgeDecks = new ArrayList<>();
        for (DeckSpec spec : req.decks) {
            Deck deck = toForgeDeck(spec, unknown);
            if (spec.hints != null) {
                spec.hints.putCombosOn(deck, GameRunner::forgeName);
            }
            forgeDecks.add(deck);
        }
        if (!unknown.isEmpty()) {
            throw new IllegalArgumentException("cards Forge does not know: " + String.join(", ", unknown));
        }

        GameRules rules = new GameRules(GameType.Commander);
        rules.setAppliedVariants(EnumSet.of(GameType.Commander));
        rules.setCommanderDamageToLose(req.rules.commanderDamage);
        rules.setFirstMulliganFree(req.rules.firstMulliganFree);
        rules.setStartingPlayerIndex(0);
        rules.setSimTimeout(req.rules.maxSeconds);
        rules.setGamesPerMatch(1);

        List<RegisteredPlayer> players = new ArrayList<>();
        Map<RegisteredPlayer, Integer> seatOf = new IdentityHashMap<>();
        for (int seat = 0; seat < seats; seat++) {
            int slot = req.seatOrder.get(seat);
            RegisteredPlayer rp = RegisteredPlayer.forCommander(forgeDecks.get(slot));
            rp.setStartingLife(req.rules.startingLife);
            String profile = seat < req.aiProfile.size() ? req.aiProfile.get(seat) : "";
            DeckSpec spec = req.decks.get(slot);
            if (req.rules.aiThreatScoring) {
                profile = derivedProfile(profile, "threat", AiProps.THREAT_SCORING, "true");
            }
            if (req.rules.aiCrackBack) {
                profile = derivedProfile(profile, "crackback", AiProps.CRACK_BACK, "true");
            }
            if (req.rules.aiCommanderMulligan) {
                profile = derivedProfile(profile, "mulligan", AiProps.COMMANDER_MULLIGAN, "true");
            }
            if (req.rules.aiSpellTiming) {
                profile = derivedProfile(profile, "timing", AiProps.SPELL_TIMING, "true");
            }
            if (req.rules.aiPodLookahead) {
                profile = derivedProfile(profile, "pod", AiProps.POD_LOOKAHEAD, "true");
            }
            if (spec.hints != null && spec.hints.themes.contains("storm")) {
                profile = derivedProfile(profile, "storm", AiProps.STORM_PLAN, "always"); // the owner says it is storm
            } else if (req.rules.aiStormPlan) {
                profile = derivedProfile(profile, "storm", AiProps.STORM_PLAN, "auto");
            }
            if (req.rules.aiFlaggedPermanents) {
                profile = derivedProfile(profile, "flagged", AiProps.FLAGGED_PERMANENTS, "true");
            }
            if (req.rules.aiFlaggedSpells) {
                profile = derivedProfile(profile, "flaggedspells", AiProps.FLAGGED_SPELLS, "true");
            }
            if (req.rules.aiCardLogic) {
                profile = derivedProfile(profile, "cardlogic", AiProps.CARD_LOGIC, "true");
            }
            if (req.rules.aiSacrificeFinish) {
                profile = derivedProfile(profile, "sacfinish", AiProps.SACRIFICE_FINISH, "true");
            }
            if (req.rules.aiPaidCostAbilities) {
                profile = derivedProfile(profile, "paidcost", AiProps.PAID_COST_ABILITIES, "true");
            }
            if (req.rules.aiTokenBlocks
                    && (req.rules.aiTokenBlocksSlots.isEmpty() || req.rules.aiTokenBlocksSlots.contains(slot))) {
                profile = derivedProfile(profile, "tokenblocks", AiProps.TOKEN_BLOCKS, "true");
            }
            if (req.rules.aiAltWins) {
                profile = derivedProfile(profile, "altwins", AiProps.ALT_WIN_DEFENSE, "true");
            }
            if (req.rules.aiLifelinkSources) {
                profile = derivedProfile(profile, "lifelinksources", AiProps.LIFELINK_SOURCES, "true");
            }
            String forced = spec.forcedArchetype();
            if (forced != null) {
                profile = forcedProfile(profile, forced);
            }
            String strategies = spec.hints == null ? null : spec.hints.forgeStrategies();
            if (strategies != null) {
                profile = derivedProfile(profile, "themes", AiProps.FLAT_MC_COMMANDER_STRATEGIES, strategies);
            }
            rp.setPlayer(GamePlayerUtil.createAiPlayer("Seat" + seat + "-" + req.decks.get(slot).name, seat, profile));
            players.add(rp);
            seatOf.put(rp, seat);
        }

        Match match = new Match(rules, players, req.gameId);
        Game game = match.createGame();
        game.setNoGUIUser();
        game.AI_TIMEOUT = req.rules.aiTimeoutSeconds;
        game.MTGSIM_TRIGGER_BATCH = req.rules.aiTriggerBatch;
        game.MTGSIM_TOKEN_CAP = req.rules.tokenCap;
        game.MTGSIM_BATCH_STATICS_ONCE = req.rules.batchStaticsOnce;
        game.AI_FLAT_MONTE_CARLO = req.rules.aiFlatMc;

        Map<Integer, Integer> seatByPlayerId = new HashMap<>();
        for (Player p : game.getRegisteredPlayers()) {
            seatByPlayerId.put(p.getId(), seatOf.get(p.getRegisteredPlayer()));
        }
        // look-ahead for some decks only: Forge's per-player switch, for testing whether it wins more
        for (Player p : game.getRegisteredPlayers()) {
            int slot = req.seatOrder.get(seatOf.get(p.getRegisteredPlayer()));
            if (req.rules.aiFlatMcSlots.contains(slot)
                    && p.getController() instanceof forge.ai.PlayerControllerAi ai) {
                ai.getAi().setFlatMonteCarloOverride(true);
            }
        }

        EventLogger logger = new EventLogger(game, req.rules, seatByPlayerId, events);
        game.subscribeToEvents(logger);
        for (Player p : game.getRegisteredPlayers()) {
            int seat = seatOf.get(p.getRegisteredPlayer());
            DeckHints h = req.decks.get(req.seatOrder.get(seat)).hints;
            if (h != null && !h.combos.isEmpty()) {
                logger.setCombos(seat, h.combos, GameRunner::forgeName);
            }
        }
        Map<Player, DeckHints> hintsOf = new HashMap<>();
        for (Player p : game.getRegisteredPlayers()) {
            DeckHints h = req.decks.get(req.seatOrder.get(seatOf.get(p.getRegisteredPlayer()))).hints;
            if (h != null && !h.isEmpty()) {
                hintsOf.put(p, h);
            }
        }
        if (!hintsOf.isEmpty()) {
            game.subscribeToEvents(new HintsAtStart(hintsOf));
        }

        long start = System.nanoTime();
        String endReason = null;
        String error = null;
        // Run the game on a helper thread so a slow game can be stopped at max_seconds. Forge treats
        // threads named "Game..." as its game thread and runs state changes inline on them, which
        // keeps the game single-threaded and deterministic.
        // The helper inherits this thread's random stream (MyRandom is inheritable).
        Thread runner = new Thread(() -> match.startGame(game), "Game mtgsim match");
        runner.setDaemon(true);
        final Throwable[] crash = new Throwable[1];
        runner.setUncaughtExceptionHandler((t, ex) -> crash[0] = ex);
        runner.start();
        // Wait for the game, checking once a second that something still happens in it. A stuck game
        // (an AI loop or a Forge hang) is stopped after max_action_seconds without a game action instead of
        // max_seconds; how long a turn takes doesn't matter.
        // Both limits count the engine's CPU time (CpuClock), so a busy computer running many engines doesn't
        // stop games that are only slow on the clock. A game that uses no CPU at all (a deadlock) is still
        // stopped by the wall clock at WALL_BACKSTOP times the limit.
        long startCpu = CpuClock.nanos();
        long cpuLimit = TimeUnit.SECONDS.toNanos(req.rules.maxSeconds);
        long deadline = start + WALL_BACKSTOP * cpuLimit;
        String stopDetail = null;
        while (runner.isAlive()) {
            long left = deadline - System.nanoTime();
            if (left <= 0) {
                stopDetail = "the game ran longer than " + WALL_BACKSTOP * req.rules.maxSeconds + " s";
                break;
            }
            runner.join(Math.max(1, Math.min(1000, TimeUnit.NANOSECONDS.toMillis(left))));
            if (!runner.isAlive()) {
                break;
            }
            if (CpuClock.nanos() - startCpu > cpuLimit) {
                stopDetail = "the game used more than " + req.rules.maxSeconds + " s of CPU time";
                break;
            }
            if (req.rules.maxActionSeconds > 0) {
                if (logger.cpuSecondsSinceAction() > req.rules.maxActionSeconds) {
                    stopDetail = "no game action for " + req.rules.maxActionSeconds + " s of CPU time in round "
                            + logger.round();
                    break;
                }
                if (logger.secondsSinceAction() > WALL_BACKSTOP * req.rules.maxActionSeconds) {
                    stopDetail = "no game action for " + WALL_BACKSTOP * req.rules.maxActionSeconds + " s in round "
                            + logger.round();
                    break;
                }
            }
        }
        if (runner.isAlive()) {
            endReason = "timeout";
            error = stopDetail;
            System.err.println("mtgsim: stopping game " + req.gameId + ": " + stopDetail);
            dumpStack(runner);
            game.setGameOver(GameEndReason.Draw);
            runner.interrupt();
            runner.join(TimeUnit.SECONDS.toMillis(20));
            if (runner.isAlive()) {
                unhealthy = true;
            }
        }
        if (crash[0] != null) {
            endReason = "error";
            error = describe(crash[0]);
            System.err.println("mtgsim: game " + req.gameId + " crashed");
            crash[0].printStackTrace();
            game.setGameOver(GameEndReason.Draw);
        }
        long durationMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start);
        if (!game.isGameOver()) {
            game.setGameOver(GameEndReason.Draw);
            endReason = endReason == null ? "error" : endReason;
        }
        if (endReason == null) {
            endReason = logger.endReason();
        }

        GameOutcome outcome = game.getOutcome();
        Integer winnerSeat = null;
        // a game the bridge stopped (turn cap, timeout, limits, errors) is a draw whatever Forge says
        boolean stoppedByBridge = endReason != null;
        if (!stoppedByBridge && outcome != null && !outcome.isDraw()
                && outcome.getWinCondition() != GameEndReason.Draw && outcome.getWinningPlayer() != null) {
            winnerSeat = seatOf.get(outcome.getWinningPlayer());
        }
        if (endReason == null) {
            endReason = winnerSeat != null ? "win" : "draw";
        }

        ObjectNode end = logger.base("game_end");
        end.put("end_reason", endReason);
        if (winnerSeat != null) {
            end.put("winner_seat", winnerSeat);
        }
        logger.emit(end);

        ObjectNode r = JSON.createObjectNode();
        r.put("type", "result");
        r.put("game_id", req.gameId);
        r.put("seed", req.seed);
        r.put("end_reason", endReason);
        if (winnerSeat != null) {
            r.put("winner_seat", winnerSeat);
            r.put("winner_slot", req.seatOrder.get(winnerSeat));
            r.put("win_round", logger.round());
        } else {
            r.putNull("winner_seat");
            r.putNull("winner_slot");
            r.putNull("win_round");
        }
        if (outcome != null) {
            r.put("win_condition", outcome.getWinCondition() == null ? null : outcome.getWinCondition().name());
            r.put("forge_turns", outcome.getLastTurnNumber());
        }
        r.put("rounds", logger.round());
        r.put("starting_seat", logger.startingSeat());
        r.put("duration_ms", durationMs);
        r.put("events", logger.eventCount());
        if (game.MTGSIM_TOKENS_CAPPED > 0) {
            r.put("tokens_capped", game.MTGSIM_TOKENS_CAPPED);
        }
        if (error != null) {
            r.put("error", error);
        }
        ArrayNode ps = r.putArray("players");
        for (Player p : game.getRegisteredPlayers()) {
            int seat = seatOf.get(p.getRegisteredPlayer());
            ObjectNode pn = JSON.createObjectNode();
            pn.put("seat", seat);
            pn.put("slot", req.seatOrder.get(seat));
            pn.put("deck", req.decks.get(req.seatOrder.get(seat)).name);
            pn.put("mulligans", logger.mulligans[seat]);
            pn.put("commander_casts", logger.commanderCasts[seat]);
            pn.put("damage_dealt", logger.damageDealt[seat]);
            ArrayNode assembled = logger.combosAssembled(seat);
            if (!assembled.isEmpty()) {
                pn.set("combos_assembled", assembled);
            }
            pn.put("final_life", p.getLife());
            pn.put("won", winnerSeat != null && winnerSeat == seat);
            if (req.rules.aiFlatMc || req.rules.aiFlatMcSlots.contains(req.seatOrder.get(seat))) {
                pn.put("look_ahead", true);
            }
            if (logger.eliminationCause[seat] != null) {
                pn.put("elimination_round", logger.eliminationRound[seat]);
                pn.put("elimination_cause", logger.eliminationCause[seat]);
                pn.put("elimination_order", logger.eliminationOrder[seat]);
                pn.put("last_loss_combat", logger.lastLossCombat[seat]);
                if (logger.eliminatedBySeat[seat] >= 0) {
                    pn.put("eliminated_by_seat", logger.eliminatedBySeat[seat]);
                }
            }
            if (p.getOutcome() != null && p.getOutcome().altWinSourceName != null) {
                pn.put("alt_win_source", p.getOutcome().altWinSourceName);
            }
            ps.add(pn);
        }
        // seats in order, so results line up with seat_order
        List<ObjectNode> sorted = new ArrayList<>();
        ps.forEach(n -> sorted.add((ObjectNode) n));
        sorted.sort((a, b) -> Integer.compare(a.get("seat").asInt(), b.get("seat").asInt()));
        ps.removeAll();
        sorted.forEach(ps::add);
        return r;
    }

    /** The exception and where it was thrown (the first few frames), so a failure can be traced from the result. */
    static String describe(Throwable t) {
        Throwable root = t;
        while (root.getCause() != null && root.getCause() != root) {
            root = root.getCause();
        }
        StringBuilder sb = new StringBuilder(root.toString());
        StackTraceElement[] frames = root.getStackTrace();
        for (int i = 0; i < Math.min(6, frames.length); i++) {
            sb.append(i == 0 ? " at " : " < ").append(frames[i].getClassName().replaceFirst("^forge\\.", ""))
                    .append('.').append(frames[i].getMethodName()).append(':').append(frames[i].getLineNumber());
        }
        return sb.toString();
    }

    /** Where a stuck game thread is, written to the bridge log for diagnosis. */
    private static void dumpStack(Thread t) {
        System.err.println("mtgsim: stuck thread " + t.getName() + " stack:");
        for (StackTraceElement f : t.getStackTrace()) {
            System.err.println("    at " + f);
        }
    }

    /** A profile like {@code base} whose deck plan is forced to {@code archetype} (Forge's FLAT_MC_DECK_PLAN). */
    static String forcedProfile(String base, String archetype) {
        return derivedProfile(base, "plan", AiProps.FLAT_MC_DECK_PLAN, archetype);
    }

    /** A profile like {@code base} with one setting changed, named {@code base+key=value}. */
    static String derivedProfile(String base, String key, AiProps prop, String value) {
        String from = base == null || base.isEmpty() ? "Default" : base;
        String name = from + "+" + key + "=" + value;
        AiProfileUtil.registerDerivedProfile(name, from, Map.of(prop, value));
        return name;
    }

    /** Puts each deck's hints on its cards when the game starts, before mulligans (the event fires on the game thread). */
    public static final class HintsAtStart {
        private final Map<Player, DeckHints> hintsOf;

        HintsAtStart(Map<Player, DeckHints> hintsOf) {
            this.hintsOf = hintsOf;
        }

        @com.google.common.eventbus.Subscribe
        public void receive(forge.game.event.GameEvent ev) {
            if (ev instanceof forge.game.event.GameEventGameStarted) {
                hintsOf.forEach((p, h) -> h.apply(p));
            } else if (ev instanceof forge.game.event.GameEventCardChangeZone e && e.card() != null) {
                // Forge rebuilds a card from its script on every zone change, which drops settings put on it at
                // run time, so put them back on the card in its new zone.
                forge.game.card.Card c = null;
                for (Player p : hintsOf.keySet()) {
                    c = p.getGame().findById(e.card().getId());
                    break;
                }
                if (c != null) {
                    DeckHints h = hintsOf.get(c.getOwner());
                    if (h != null) {
                        h.applyTo(c);
                    }
                }
            }
        }
    }
}
