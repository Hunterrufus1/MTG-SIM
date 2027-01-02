package mtgsim.bridge;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

import forge.deck.Deck;
import forge.game.Game;
import forge.game.GameEndReason;
import forge.game.GameRules;
import forge.game.GameState;
import forge.game.GameType;
import forge.game.Match;
import forge.game.card.Card;
import forge.game.player.Player;
import forge.game.player.RegisteredPlayer;
import forge.game.zone.ZoneType;
import forge.player.GamePlayerUtil;
import forge.util.MyRandom;

/**
 * Plays a board-state puzzle with AI in every seat and reports the final state, so the harness can
 * check the AI's answer. The state uses Forge's GameState format with p0..p3 keys
 * (p0life=, p0hand=, p0battlefield=, activeplayer=p0, activephase=MAIN1, ...).
 */
public final class PuzzleRunner {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final List<ZoneType> ZONES = List.of(
            ZoneType.Battlefield, ZoneType.Hand, ZoneType.Graveyard, ZoneType.Exile, ZoneType.Library, ZoneType.Command);

    public static final class Request {
        public String puzzleId = "";
        public int players = 2;
        /** GameState lines. */
        public List<String> state = new ArrayList<>();
        /** Stop when more than this many new turns have begun; 0 = only the current turn. */
        public int turns = 0;
        public long seed = 1;
        public List<String> aiProfile = new ArrayList<>();
        public RulesConfig rules = new RulesConfig();
        /** Play under Commander rules (a commander put into exile or a graveyard may go to the command zone). */
        public boolean commander = false;
        /** Each seat's deck hints (themes and card tags); a seat past the end, or null, has none. */
        public List<DeckHints> hints = new ArrayList<>();
    }

    public ObjectNode run(Request req, Consumer<ObjectNode> events) throws Exception {
        req.rules.validate();
        if (req.players < 2 || req.players > 4) {
            throw new IllegalArgumentException("players must be 2 to 4");
        }
        final ObjectNode[] result = new ObjectNode[1];
        final Exception[] failure = new Exception[1];
        Thread t = new Thread(() -> {
            try {
                result[0] = play(req, events);
            } catch (Exception e) {
                failure[0] = e;
            } finally {
                GameRunner.forgetGame();
            }
        }, "Game mtgsim puzzle runner");
        t.setDaemon(true);
        t.start();
        t.join(TimeUnit.SECONDS.toMillis(req.rules.maxSeconds + 30L));
        if (t.isAlive()) {
            throw new IllegalStateException("puzzle did not finish in time");
        }
        if (failure[0] != null) {
            throw failure[0];
        }
        return result[0];
    }

    private ObjectNode play(Request req, Consumer<ObjectNode> events) throws Exception {
        MyRandom.setRandom(new Random(req.seed));
        GameRules rules = new GameRules(GameType.Puzzle);
        rules.setAppliedVariants(req.commander ? EnumSet.of(GameType.Puzzle, GameType.Commander)
                : EnumSet.of(GameType.Puzzle));
        for (DeckHints h : req.hints) {
            if (h != null) {
                h.validate();
            }
        }
        rules.setGamesPerMatch(1);
        rules.setCommanderDamageToLose(req.rules.commanderDamage);

        List<RegisteredPlayer> players = new ArrayList<>();
        for (int seat = 0; seat < req.players; seat++) {
            Deck deck = new Deck();
            if (seat < req.hints.size() && req.hints.get(seat) != null) {
                req.hints.get(seat).putCombosOn(deck, GameRunner::forgeName);
            }
            RegisteredPlayer rp = new RegisteredPlayer(deck);
            rp.setStartingHand(0);
            String profile = seat < req.aiProfile.size() ? req.aiProfile.get(seat) : "";
            if (req.rules.aiThreatScoring) {
                profile = GameRunner.derivedProfile(profile, "threat", forge.ai.AiProps.THREAT_SCORING, "true");
            }
            if (req.rules.aiCrackBack) {
                profile = GameRunner.derivedProfile(profile, "crackback", forge.ai.AiProps.CRACK_BACK, "true");
            }
            if (req.rules.aiCommanderMulligan) {
                profile = GameRunner.derivedProfile(profile, "mulligan", forge.ai.AiProps.COMMANDER_MULLIGAN, "true");
            }
            if (req.rules.aiSpellTiming) {
                profile = GameRunner.derivedProfile(profile, "timing", forge.ai.AiProps.SPELL_TIMING, "true");
            }
            if (req.rules.aiPodLookahead) {
                profile = GameRunner.derivedProfile(profile, "pod", forge.ai.AiProps.POD_LOOKAHEAD, "true");
            }
            if (req.rules.aiStormPlan) {
                profile = GameRunner.derivedProfile(profile, "storm", forge.ai.AiProps.STORM_PLAN, "auto");
            }
            if (req.rules.aiFlaggedPermanents) {
                profile = GameRunner.derivedProfile(profile, "flagged", forge.ai.AiProps.FLAGGED_PERMANENTS, "true");
            }
            if (req.rules.aiFlaggedSpells) {
                profile = GameRunner.derivedProfile(profile, "flaggedspells", forge.ai.AiProps.FLAGGED_SPELLS, "true");
            }
            if (req.rules.aiCardLogic) {
                profile = GameRunner.derivedProfile(profile, "cardlogic", forge.ai.AiProps.CARD_LOGIC, "true");
            }
            if (req.rules.aiSacrificeFinish) {
                profile = GameRunner.derivedProfile(profile, "sacfinish", forge.ai.AiProps.SACRIFICE_FINISH, "true");
            }
            if (req.rules.aiPaidCostAbilities) {
                profile = GameRunner.derivedProfile(profile, "paidcost", forge.ai.AiProps.PAID_COST_ABILITIES, "true");
            }
            if (req.rules.aiTokenBlocks) {
                profile = GameRunner.derivedProfile(profile, "tokenblocks", forge.ai.AiProps.TOKEN_BLOCKS, "true");
            }
            if (req.rules.aiAltWins) {
                profile = GameRunner.derivedProfile(profile, "altwins", forge.ai.AiProps.ALT_WIN_DEFENSE, "true");
            }
            if (req.rules.aiLifelinkSources) {
                profile = GameRunner.derivedProfile(profile, "lifelinksources", forge.ai.AiProps.LIFELINK_SOURCES, "true");
            }
            rp.setPlayer(GamePlayerUtil.createAiPlayer("P" + seat, seat, profile));
            players.add(rp);
        }
        Match match = new Match(rules, players, req.puzzleId);
        Game game = match.createGame();
        game.setNoGUIUser();
        game.AI_TIMEOUT = req.rules.aiTimeoutSeconds;
        game.MTGSIM_TRIGGER_BATCH = req.rules.aiTriggerBatch;
        game.MTGSIM_TOKEN_CAP = req.rules.tokenCap;
        game.MTGSIM_BATCH_STATICS_ONCE = req.rules.batchStaticsOnce;
        game.AI_FLAT_MONTE_CARLO = req.rules.aiFlatMc;

        Map<Integer, Integer> seatByPlayerId = new HashMap<>();
        for (Player p : game.getRegisteredPlayers()) {
            seatByPlayerId.put(p.getId(), players.indexOf(p.getRegisteredPlayer()));
        }
        RulesConfig noCap = new RulesConfig();
        noCap.turnCap = 0;
        noCap.maxEvents = req.rules.maxEvents;
        EventLogger logger = new EventLogger(game, noCap, seatByPlayerId, events);
        game.subscribeToEvents(logger);
        for (int seat = 0; seat < req.hints.size() && seat < req.players; seat++) {
            DeckHints h = req.hints.get(seat);
            if (h != null && !h.combos.isEmpty()) {
                logger.setCombos(seat, h.combos, GameRunner::forgeName);
            }
        }

        Map<Player, DeckHints> hintsOf = new HashMap<>();
        for (Player p : game.getRegisteredPlayers()) {
            int seat = seatByPlayerId.get(p.getId());
            if (seat < req.hints.size() && req.hints.get(seat) != null) {
                hintsOf.put(p, req.hints.get(seat));
            }
        }
        if (!hintsOf.isEmpty()) {
            // puts the hints back on a card after each zone change; the puzzle's own cards get them once it is set up
            game.subscribeToEvents(new GameRunner.HintsAtStart(hintsOf));
        }

        GameState state = new GameState();
        state.parse(req.state);

        // The hook runs after Forge's own first-turn setup; only turns that begin after it count.
        // Forge treats threads named "Game..." as its game thread and runs state changes inline on them.
        Thread runner = new Thread(() -> match.startGame(game, () -> {
            state.applyToGame(game);
            hintsOf.forEach((p, h) -> h.apply(p));
            logger.setTurnStartLimit(req.turns);
        }), "Game mtgsim puzzle");
        runner.setDaemon(true);
        final Throwable[] crash = new Throwable[1];
        runner.setUncaughtExceptionHandler((th, ex) -> crash[0] = ex);
        runner.start();
        runner.join(TimeUnit.SECONDS.toMillis(req.rules.maxSeconds));
        String endReason = logger.endReason();
        if (runner.isAlive()) {
            endReason = "timeout";
            game.setGameOver(GameEndReason.Draw);
            runner.interrupt();
            runner.join(TimeUnit.SECONDS.toMillis(20));
        }
        if (crash[0] != null) {
            throw new IllegalStateException("puzzle crashed: " + crash[0], crash[0]);
        }

        ObjectNode r = JSON.createObjectNode();
        r.put("type", "puzzle_result");
        r.put("puzzle_id", req.puzzleId);
        r.put("end_reason", endReason == null ? "game_over" : endReason);
        ArrayNode ps = r.putArray("players");
        Player[] bySeat = new Player[req.players];
        for (Player p : game.getRegisteredPlayers()) {
            bySeat[seatByPlayerId.get(p.getId())] = p;
        }
        for (int seat = 0; seat < req.players; seat++) {
            Player p = bySeat[seat];
            ObjectNode pn = ps.addObject();
            pn.put("seat", seat);
            pn.put("life", p.getLife());
            boolean lost = p.getOutcome() != null && p.getOutcome().lossState != null;
            pn.put("lost", lost);
            boolean won = p.getOutcome() != null && p.getOutcome().lossState == null && !game.getOutcome().isDraw()
                    && game.getOutcome().getWinCondition() != GameEndReason.Draw;
            pn.put("won", won && !"puzzle_turns".equals(endReason) && !"timeout".equals(endReason));
            if (lost) {
                pn.put("loss", p.getOutcome().lossState.name());
            }
            ObjectNode zones = pn.putObject("zones");
            for (ZoneType z : ZONES) {
                ArrayNode names = zones.putArray(z.name().toLowerCase());
                List<String> sorted = new ArrayList<>();
                for (Card c : p.getCardsIn(z)) {
                    sorted.add(c.getName());
                }
                String[] arr = sorted.toArray(new String[0]);
                Arrays.sort(arr);
                for (String n : arr) {
                    names.add(n);
                }
            }
        }
        return r;
    }
}
