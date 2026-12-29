package mtgsim.bridge;

import forge.ai.PlayerControllerAi;
import forge.ai.simulation.ComboPlan;
import forge.ai.simulation.CommanderPlan;
import forge.ai.simulation.DeckPlan;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Map.Entry;
import java.util.function.Consumer;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.google.common.eventbus.Subscribe;

import forge.game.Game;
import forge.game.GameEndReason;
import forge.game.GameEntityView;
import forge.game.card.Card;
import forge.game.card.CardView;
import forge.game.event.GameEvent;
import forge.game.event.GameEventAttackersDeclared;
import forge.game.event.GameEventBlockersDeclared;
import forge.game.event.EventValueChangeType;
import forge.game.event.GameEventCardChangeZone;
import forge.game.event.GameEventCardCounters;
import forge.game.event.GameEventCardDamaged;
import forge.game.event.GameEventCardStatsChanged;
import forge.game.event.GameEventGameStarted;
import forge.game.event.GameEventLandPlayed;
import forge.game.event.GameEventMulligan;
import forge.game.event.GameEventPlayerDamaged;
import forge.game.event.GameEventPlayerLivesChanged;
import forge.game.event.GameEventPlayerPriority;
import forge.game.event.GameEventSpellAbilityCast;
import forge.game.event.GameEventSpellResolved;
import forge.game.event.GameEventTurnBegan;
import forge.game.event.GameEventTurnPhase;
import forge.game.event.GameEventZone;
import forge.game.keyword.Keyword;
import forge.game.phase.PhaseType;
import forge.game.player.Player;
import forge.game.player.PlayerOutcome;
import forge.game.player.PlayerView;
import forge.game.zone.ZoneType;

/**
 * Turns Forge game events into GameEvent JSON (see the plan's data model) and keeps the per-player
 * counters the result needs. It also enforces the round cap and the event limit, because both are
 * decided at event time.
 *
 * Runs on the game thread: Guava's EventBus delivers synchronously.
 */
public final class EventLogger {
    private static final ObjectMapper JSON = new ObjectMapper();

    private final Game game;
    private final RulesConfig rules;
    private final Consumer<ObjectNode> sink;
    private final Map<Integer, Integer> seatByPlayerId;
    private final int seats;
    private RoundCounter rounds;
    private int seq = 0;
    private String endReason = null;
    // when the last game action happened (see isAction), read by the runner's stall check on another thread
    private volatile long lastActionNanos = System.nanoTime();
    private volatile long lastActionCpuNanos = CpuClock.nanos();
    /** Who last got priority, by player id (-1: nobody yet). */
    private int priorityPlayer = -1;
    // card id -> seat controlling it on the battlefield, to spot control changes (Forge moves a stolen
    // permanent between battlefields without a GameEventCardChangeZone)
    private final Map<Integer, Integer> battlefieldSeat = new HashMap<>();
    // card id -> the last card_stats logged for it (power/toughness and counters), so only changes are logged
    private final Map<Integer, String> lastStats = new HashMap<>();

    // per seat counters for the result
    final int[] mulligans;
    final int[] commanderCasts;
    /** Per seat: the deck's listed combos (deck hints), as the deck names the cards and as Forge does. */
    private final List<List<String>>[] combos;
    private final List<List<String>>[] comboForgeNames;
    /** Per seat: the round each combo was first assembled in (-1: not yet). */
    final int[][] comboRound;
    /** Per seat: the names of the spells the player cast this game (a combo's instant or sorcery counts once cast). */
    private final java.util.Set<String>[] castNames;
    final int[] damageDealt;
    final int[] eliminationRound;
    final int[] eliminatedBySeat;
    final String[] eliminationCause;
    /** 1 for the first player out, 2 for the next, ... (0 = not eliminated). */
    final int[] eliminationOrder;
    private int eliminated = 0;
    /** Whether the last life lost by each seat came from combat damage. */
    final boolean[] lastLossCombat;
    private final int[] lastDamagerSeat;
    private int startingSeat = -1;
    /** Puzzles: stop when more than this many turns have begun (-1 = no limit). */
    private int turnStartLimit = -1;
    private int turnStarts = 0;

    public EventLogger(Game game, RulesConfig rules, Map<Integer, Integer> seatByPlayerId, Consumer<ObjectNode> sink) {
        this.game = game;
        this.rules = rules;
        this.sink = sink;
        this.seatByPlayerId = seatByPlayerId;
        this.seats = seatByPlayerId.size();
        mulligans = new int[seats];
        commanderCasts = new int[seats];
        @SuppressWarnings("unchecked")
        List<List<String>>[] c = new List[seats];
        @SuppressWarnings("unchecked")
        List<List<String>>[] f = new List[seats];
        @SuppressWarnings("unchecked")
        java.util.Set<String>[] cn = new java.util.Set[seats];
        combos = c;
        comboForgeNames = f;
        castNames = cn;
        comboRound = new int[seats][];
        for (int i = 0; i < seats; i++) {
            combos[i] = List.of();
            comboForgeNames[i] = List.of();
            castNames[i] = new java.util.HashSet<>();
            comboRound[i] = new int[0];
        }
        damageDealt = new int[seats];
        eliminationRound = new int[seats];
        eliminatedBySeat = new int[seats];
        eliminationCause = new String[seats];
        eliminationOrder = new int[seats];
        lastLossCombat = new boolean[seats];
        lastDamagerSeat = new int[seats];
        java.util.Arrays.fill(eliminatedBySeat, -1);
        java.util.Arrays.fill(lastDamagerSeat, -1);
    }

    /** Starts counting turn starts from now (puzzles call this once the board is set up). */
    public void setTurnStartLimit(int limit) {
        this.turnStartLimit = limit;
        this.turnStarts = 0;
    }

    public String endReason() {
        return endReason;
    }

    /** Seconds since the last game action (or since the logger was made, before the first one). */
    public double secondsSinceAction() {
        return (System.nanoTime() - lastActionNanos) / 1e9;
    }

    /** CPU seconds the engine has used since the last game action (see CpuClock). */
    public double cpuSecondsSinceAction() {
        return (CpuClock.nanos() - lastActionCpuNanos) / 1e9;
    }

    /**
     * Whether an event means the game moved on: a turn or step began, a player did something or passed priority to
     * the next player, or something changed in play. Left out are events a stuck AI can cause without getting
     * anywhere: stats re-applied, lands tapped and mana added for a spell that is then not cast, and priority coming
     * back to the same player.
     */
    boolean isAction(GameEvent ev) {
        if (ev instanceof GameEventPlayerPriority e) {
            int p = e.priority() == null ? -1 : e.priority().getId();
            boolean moved = p != priorityPlayer;
            priorityPlayer = p;
            return moved;
        }
        return ev instanceof GameEventGameStarted
                || ev instanceof GameEventMulligan
                || ev instanceof GameEventTurnBegan
                || ev instanceof GameEventTurnPhase
                || ev instanceof GameEventLandPlayed
                || ev instanceof GameEventSpellAbilityCast
                || ev instanceof GameEventSpellResolved
                || ev instanceof GameEventAttackersDeclared
                || ev instanceof GameEventBlockersDeclared
                || ev instanceof GameEventPlayerDamaged
                || ev instanceof GameEventCardDamaged
                || ev instanceof GameEventPlayerLivesChanged
                || ev instanceof GameEventCardChangeZone
                || ev instanceof GameEventCardCounters;
    }

    public int round() {
        return rounds == null ? 0 : rounds.round();
    }

    public int startingSeat() {
        return startingSeat;
    }

    public int eventCount() {
        return seq;
    }

    @Subscribe
    public void receive(GameEvent ev) {
        if (isAction(ev)) {
            lastActionNanos = System.nanoTime();
            lastActionCpuNanos = CpuClock.nanos();
        }
        try {
            handle(ev);
        } catch (RuntimeException e) {
            // logging must never break a game; report and carry on
            ObjectNode n = base("bridge_warning");
            n.put("message", e.toString());
            emit(n);
        }
    }

    /**
     * What Forge's AI makes of a seat's deck: its archetype, the commander's strategies and the combos it knows.
     * The AI reads this once per game and plays to it; we log it so reports can group decks by archetype.
     */
    private void emitDeckPlan(Player p) {
        if (!(p.getController() instanceof PlayerControllerAi ai)) {
            return;
        }
        DeckPlan plan;
        try {
            plan = ai.getAi().deckPlan(p);
        } catch (RuntimeException e) {
            return; // a plan Forge can't read changes nothing in the game; the report just won't group this seat
        }
        ObjectNode n = base("deck_plan");
        n.put("seat", seat(p.getView()));
        n.put("archetype", plan.archetype.name().toLowerCase(java.util.Locale.ROOT));
        // set by the deck's owner (GameRunner.forcedProfile) rather than worked out by Forge
        String profile = p.getLobbyPlayer() instanceof forge.ai.LobbyPlayerAi lp ? lp.getAiProfile() : "";
        n.put("forced", profile.contains("+plan="));
        n.put("themes_forced", profile.contains("+themes="));
        ArrayNode strategies = n.putArray("strategies");
        for (CommanderPlan.Strategy s : plan.commander.getStrategies()) {
            strategies.add(s.name().toLowerCase(java.util.Locale.ROOT));
        }
        ArrayNode combos = n.putArray("combos");
        for (CommanderPlan.KnownCombo c : plan.commander.getCombos()) {
            combos.add(c.name);
        }
        for (ComboPlan.Combo c : plan.combos.getCombos()) {
            combos.add(c.kind.name().toLowerCase(java.util.Locale.ROOT));
        }
        emit(n);
    }

    private void handle(GameEvent ev) {
        if (ev instanceof GameEventGameStarted e) {
            startingSeat = seat(e.firstTurn());
            rounds = new RoundCounter(seats, startingSeat);
            ObjectNode n = base("game_start");
            n.put("starting_seat", startingSeat);
            emitWithState(n);
            for (Player p : game.getRegisteredPlayers()) {
                emitDeckPlan(p);
            }
        } else if (ev instanceof GameEventTurnBegan e) {
            int seat = seat(e.turnOwner());
            int round = rounds.onTurnBegan(seat);
            if (turnStarts == 0) {
                emitOpeningHands();
            }
            ObjectNode n = base("turn_start");
            n.put("seat", seat);
            n.put("forge_turn", e.turnNumber());
            // each player's threat score (public information only: board, hand size, life, commander damage)
            ObjectNode threats = n.putObject("threats");
            for (Player p : game.getRegisteredPlayers()) {
                if (!p.hasLost()) {
                    threats.put(String.valueOf(seatOrMinus(p.getId())), forge.ai.ThreatScore.of(p));
                }
            }
            emitWithState(n);
            turnStarts++;
            if (turnStartLimit >= 0 && turnStarts > turnStartLimit && !game.isGameOver()) {
                endReason = "puzzle_turns";
                game.setGameOver(GameEndReason.Draw);
            } else if (rules.turnCap > 0 && round >= rules.turnCap && !game.isGameOver()) {
                endReason = "turn_cap";
                game.setGameOver(GameEndReason.Draw);
            }
        } else if (ev instanceof GameEventTurnPhase e) {
            // Board snapshots for the blunder detector: before combat and at the end step.
            if (e.phase() == PhaseType.COMBAT_BEGIN || e.phase() == PhaseType.END_OF_TURN) {
                ObjectNode n = base(e.phase() == PhaseType.COMBAT_BEGIN ? "combat_snapshot" : "end_step_snapshot");
                n.set("board", board());
                emitWithState(n);
            }
        } else if (ev instanceof GameEventMulligan e) {
            int seat = seat(e.player());
            mulligans[seat]++;
            ObjectNode n = base("mulligan");
            n.put("seat", seat);
            emit(n);
        } else if (ev instanceof GameEventLandPlayed e) {
            ObjectNode n = base("land_played");
            n.put("seat", seat(e.player()));
            n.set("card", card(e.land()));
            emit(n);
        } else if (ev instanceof GameEventSpellAbilityCast e) {
            CardView host = e.sa().getHostCard();
            boolean spell = e.sa().isSpell();
            ObjectNode n = base(spell ? "spell_cast" : "ability_activated");
            n.set("source", card(host));
            // who cast it: not always the card's owner (Tinybones, stolen creatures, cards cast from exile)
            if (e.si() != null && e.si().getActivatingPlayer() != null) {
                n.put("seat", seat(e.si().getActivatingPlayer()));
            }
            n.put("text", e.sa().getDescription());
            if (e.targetDescription() != null && !e.targetDescription().isEmpty()) {
                n.put("targets", e.targetDescription());
            }
            if (spell && host != null && host.isCommander() && host.getOwner() != null) {
                commanderCasts[seat(host.getOwner())]++;
            }
            emit(n);
            if (spell && host != null && e.si() != null && e.si().getActivatingPlayer() != null) {
                int caster = seat(e.si().getActivatingPlayer());
                if (caster >= 0 && caster < seats) {
                    castNames[caster].add(host.getName());
                    checkCombos(caster);
                }
            }
        } else if (ev instanceof GameEventSpellResolved e) {
            ObjectNode n = base("resolve");
            n.set("source", card(e.spell().getHostCard()));
            n.put("fizzled", e.hasFizzled());
            emit(n);
        } else if (ev instanceof GameEventAttackersDeclared e) {
            ObjectNode n = base("attack");
            n.put("seat", seat(e.player()));
            ArrayNode list = n.putArray("attackers");
            for (Entry<GameEntityView, CardView> a : e.attackersMap().entries()) {
                ObjectNode an = list.addObject();
                an.set("card", card(a.getValue()));
                if (a.getKey() instanceof PlayerView pv) {
                    an.put("defender_seat", seat(pv));
                } else if (a.getKey() instanceof CardView cv) {
                    an.set("defender_card", card(cv));
                }
            }
            emit(n);
        } else if (ev instanceof GameEventBlockersDeclared e) {
            ObjectNode n = base("block");
            n.put("seat", seat(e.defendingPlayer()));
            ArrayNode list = n.putArray("blocks");
            // Forge maps an unblocked attacker to itself; leave those out.
            e.blockers().values().forEach(mm -> mm.entries().forEach(b -> {
                if (b.getKey() == b.getValue() || b.getKey().getId() == b.getValue().getId()) {
                    return;
                }
                ObjectNode bn = list.addObject();
                bn.set("attacker", card(b.getKey()));
                bn.set("blocker", card(b.getValue()));
            }));
            emit(n);
        } else if (ev instanceof GameEventPlayerDamaged e) {
            int target = seat(e.target());
            ObjectNode n = base("damage");
            n.set("source", card(e.source()));
            ObjectNode t = n.putObject("target");
            t.put("player", target);
            n.put("amount", e.amount());
            n.put("combat", e.combat());
            if (e.source() != null && e.source().getController() != null) {
                int src = seat(e.source().getController());
                lastDamagerSeat[target] = src;
                if (src != target) {
                    damageDealt[src] += e.amount();
                }
            }
            lastLossCombat[target] = e.combat();
            emitWithState(n);
        } else if (ev instanceof GameEventPlayerLivesChanged e) {
            ObjectNode n = base("life_change");
            int seat = seat(e.player());
            n.put("seat", seat);
            n.put("from", e.oldLives());
            n.put("to", e.newLives());
            emitWithState(n);
        } else if (ev instanceof GameEventCardChangeZone e) {
            ZoneType from = e.from() == null ? null : e.from().zoneType();
            ZoneType to = e.to() == null ? null : e.to().zoneType();
            boolean draw = from == ZoneType.Library && to == ZoneType.Hand;
            ObjectNode n = base(draw ? "draw" : "zone_change");
            n.set("card", card(e.card()));
            if (from != null) {
                n.put("from", from.name());
            }
            if (to != null) {
                n.put("to", to.name());
            }
            // the zone's player: for the battlefield that's the controller, which isn't always the owner
            if (e.to() != null && e.to().player() != null) {
                n.put("seat", seat(e.to().player()));
            }
            if (from == ZoneType.Battlefield && to != ZoneType.Battlefield && e.card() != null) {
                battlefieldSeat.remove(e.card().getId());
                lastStats.remove(e.card().getId());
            }
            emit(n);
            if (to == ZoneType.Battlefield && e.card() != null) {
                // a creature can enter with counters, or with its stats changed by a static ability
                emitStats(battlefield().get(e.card().getId()));
            }
            if (to == ZoneType.Battlefield && e.to().player() != null) {
                checkCombos(seat(e.to().player()));
            }
        } else if (ev instanceof GameEventCardCounters e) {
            if (e.card() != null) {
                emitStats(battlefield().get(e.card().getId()));
            }
        } else if (ev instanceof GameEventCardStatsChanged e) {
            // counters, pumps and static abilities (Maha, Its Feathers Night setting base toughness 1)
            Map<Integer, Card> bf = battlefield();
            for (CardView cv : e.cards()) {
                if (cv != null && bf.containsKey(cv.getId())) {
                    emitStats(bf.get(cv.getId()));
                }
            }
        } else if (ev instanceof GameEventZone e
                && e.zoneType() == ZoneType.Battlefield
                && e.mode() == EventValueChangeType.Added
                && e.card() != null
                && e.player() != null) {
            int to = seat(e.player());
            Integer was = battlefieldSeat.put(e.card().getId(), to);
            if (was != null && was != to && to >= 0) {
                ObjectNode n = base("control_change");
                n.set("card", card(e.card()));
                n.put("seat", to);
                n.put("from_seat", was);
                emit(n);
            }
        }
        checkEliminations();
        if (seq >= rules.maxEvents && !game.isGameOver()) {
            endReason = "event_limit";
            game.setGameOver(GameEndReason.Draw);
        }
    }

    /** Every permanent on the battlefield, by card id. */
    private Map<Integer, Card> battlefield() {
        Map<Integer, Card> out = new HashMap<>();
        for (Player p : game.getPlayers()) {
            for (Card c : p.getCardsIn(ZoneType.Battlefield)) {
                out.put(c.getId(), c);
            }
        }
        return out;
    }

    /**
     * Logs card_stats when a permanent's power, toughness or counters differ from what was last logged for it:
     * public information, for the replay board. Power and toughness are the current ones (counters, pumps,
     * static abilities), and only for creatures.
     */
    private void emitStats(Card c) {
        if (c == null) {
            return;
        }
        int id = c.getId();
        Map<String, Integer> counters = new java.util.TreeMap<>();
        for (com.google.common.collect.Multiset.Entry<forge.game.card.CounterType> ce : c.getCounters().entrySet()) {
            counters.merge(ce.getElement().getName(), ce.getCount(), Integer::sum);
        }
        boolean creature = c.isCreature();
        if (!creature && counters.isEmpty() && !lastStats.containsKey(id)) {
            return; // a land or other permanent with nothing to show
        }
        String key = (creature ? c.getNetPower() + "/" + c.getNetToughness() : "-") + " " + counters;
        if (key.equals(lastStats.put(id, key))) {
            return;
        }
        ObjectNode n = base("card_stats");
        n.set("card", card(CardView.get(c)));
        if (creature) {
            n.put("power", c.getNetPower());
            n.put("toughness", c.getNetToughness());
        }
        ObjectNode cn = n.putObject("counters");
        counters.forEach(cn::put);
        emit(n);
    }

    /** Emits player_eliminated for anyone who lost since the last event. */
    private void checkEliminations() {
        for (Player p : game.getRegisteredPlayers()) {
            Integer seat = seatByPlayerId.get(p.getId());
            if (seat == null || eliminationCause[seat] != null) {
                continue;
            }
            PlayerOutcome out = p.getOutcome();
            if (out == null || out.lossState == null) {
                continue;
            }
            eliminationCause[seat] = out.lossState.name();
            eliminationRound[seat] = round();
            eliminationOrder[seat] = ++eliminated;
            eliminatedBySeat[seat] = lastDamagerSeat[seat];
            ObjectNode n = base("player_eliminated");
            n.put("seat", seat);
            n.put("cause", out.lossState.name());
            n.put("last_loss_combat", lastLossCombat[seat]);
            if (lastDamagerSeat[seat] >= 0) {
                n.put("by_seat", lastDamagerSeat[seat]);
            }
            if (out.loseConditionSpell != null) {
                n.put("spell", out.loseConditionSpell);
            }
            emitWithState(n);
        }
    }

    ObjectNode base(String type) {
        ObjectNode n = JSON.createObjectNode();
        n.put("seq", seq++);
        n.put("turn", round());
        PhaseType phase = game.getPhaseHandler().getPhase();
        if (phase != null) {
            n.put("phase", phase.name().toLowerCase());
        }
        Player active = game.getPhaseHandler().getPlayerTurn();
        if (active != null) {
            n.put("active", seatOrMinus(active.getId()));
        }
        n.put("type", type);
        return n;
    }

    /** The seat's listed combos (deck hints), and how Forge names their cards; logged once each when assembled. */
    void setCombos(int seat, List<List<String>> deckNames, java.util.function.UnaryOperator<String> forgeName) {
        combos[seat] = deckNames;
        List<List<String>> f = new java.util.ArrayList<>();
        for (List<String> combo : deckNames) {
            List<String> names = new java.util.ArrayList<>();
            for (String n : combo) {
                String fn = forgeName.apply(n);
                names.add(fn == null ? n : fn);
            }
            f.add(names);
        }
        comboForgeNames[seat] = f;
        comboRound[seat] = new int[deckNames.size()];
        java.util.Arrays.fill(comboRound[seat], -1);
    }

    /** The combos the seat's listed combos as JSON for the result: cards and the round each was first assembled in. */
    ArrayNode combosAssembled(int seat) {
        ArrayNode out = JSON.createArrayNode();
        for (int i = 0; i < combos[seat].size(); i++) {
            if (comboRound[seat][i] >= 0) {
                ObjectNode n = out.addObject();
                ArrayNode cards = n.putArray("cards");
                combos[seat].get(i).forEach(cards::add);
                n.put("round", comboRound[seat][i]);
            }
        }
        return out;
    }

    /**
     * Logs each of the seat's listed combos the first time it is assembled: every card of it is on the battlefield
     * under the seat's control, or (an instant or sorcery) was cast by the seat this game. Public information only.
     */
    private void checkCombos(Integer seat) {
        if (seat == null || seat < 0 || seat >= seats || combos[seat].isEmpty()) {
            return;
        }
        java.util.Set<String> inPlay = null;
        for (int i = 0; i < combos[seat].size(); i++) {
            if (comboRound[seat][i] >= 0) {
                continue;
            }
            if (inPlay == null) {
                inPlay = new java.util.HashSet<>();
                for (Player p : game.getPlayers()) {
                    if (seat.equals(seatByPlayerId.get(p.getId()))) {
                        for (Card c : p.getCardsIn(ZoneType.Battlefield)) {
                            inPlay.add(c.getName());
                        }
                    }
                }
            }
            boolean all = true;
            for (String n : comboForgeNames[seat].get(i)) {
                all &= inPlay.contains(n) || castNames[seat].contains(n);
            }
            if (all) {
                comboRound[seat][i] = round();
                ObjectNode n = base("combo_assembled");
                n.put("seat", seat);
                ArrayNode cards = n.putArray("cards");
                combos[seat].get(i).forEach(cards::add);
                emit(n);
            }
        }
    }

    void emit(ObjectNode n) {
        sink.accept(n);
    }

    private void emitWithState(ObjectNode n) {
        n.set("state", state());
        emit(n);
    }

    /** Life by seat and commander damage as "ownerSeat->targetSeat" (largest single commander). */
    ObjectNode state() {
        ObjectNode s = JSON.createObjectNode();
        int[] life = new int[seats];
        Map<String, Integer> cmdr = new HashMap<>();
        for (Player p : game.getRegisteredPlayers()) {
            Integer seat = seatByPlayerId.get(p.getId());
            if (seat == null) {
                continue;
            }
            life[seat] = p.getLife();
            for (Entry<Card, Integer> d : p.getCommanderDamage()) {
                Player owner = d.getKey().getOwner();
                if (owner == null) {
                    continue;
                }
                String key = seatOrMinus(owner.getId()) + "->" + seat;
                cmdr.merge(key, d.getValue(), Math::max);
            }
        }
        ArrayNode la = s.putArray("life");
        for (int l : life) {
            la.add(l);
        }
        ObjectNode cd = s.putObject("cmdr_damage");
        List<String> keys = new ArrayList<>(cmdr.keySet());
        java.util.Collections.sort(keys);
        for (String k : keys) {
            cd.put(k, cmdr.get(k));
        }
        return s;
    }

    /**
     * The hand each player kept, for mulligan stats. Server-side only: it names the cards in every hand.
     */
    private void emitOpeningHands() {
        ObjectNode n = base("opening_hands");
        ArrayNode players = n.putArray("players");
        for (Player p : game.getRegisteredPlayers()) {
            Integer seat = seatByPlayerId.get(p.getId());
            if (seat == null) {
                continue;
            }
            ObjectNode pn = players.addObject();
            pn.put("seat", seat);
            pn.put("mulligans", mulligans[seat]);
            int lands = 0;
            ArrayNode cards = pn.putArray("cards");
            for (Card c : p.getCardsIn(ZoneType.Hand)) {
                cards.add(c.getName());
                if (c.isLand()) {
                    lands++;
                }
            }
            pn.put("size", cards.size());
            pn.put("lands", lands);
        }
        emit(n);
    }

    /**
     * What each player has, for the blunder detector. Server-side only: it includes hands.
     * Mana is approximated by untapped lands.
     */
    private ArrayNode board() {
        ArrayNode players = JSON.createArrayNode();
        for (Player p : game.getRegisteredPlayers()) {
            Integer seat = seatByPlayerId.get(p.getId());
            if (seat == null || p.hasLost()) {
                continue;
            }
            ObjectNode pn = players.addObject();
            pn.put("seat", seat);
            int untappedLands = 0;
            ArrayNode creatures = pn.putArray("creatures");
            for (Card c : p.getCardsIn(ZoneType.Battlefield)) {
                if (c.isLand() && !c.isTapped()) {
                    untappedLands++;
                }
                if (c.isCreature()) {
                    ObjectNode cn = creatures.addObject();
                    cn.put("card", c.getName());
                    cn.put("id", c.getId());
                    cn.put("power", c.getNetPower());
                    cn.put("toughness", c.getNetToughness());
                    cn.put("tapped", c.isTapped());
                    cn.put("sick", c.isSick());
                }
            }
            pn.put("untapped_lands", untappedLands);
            ArrayNode hand = pn.putArray("hand");
            for (Card c : p.getCardsIn(ZoneType.Hand)) {
                ObjectNode hn = hand.addObject();
                hn.put("card", c.getName());
                hn.put("cmc", c.getCMC());
                hn.put("land", c.isLand());
                hn.put("instant_speed", c.isInstant() || c.hasKeyword(Keyword.FLASH));
            }
        }
        return players;
    }

    private ObjectNode card(CardView c) {
        ObjectNode n = JSON.createObjectNode();
        if (c == null) {
            return n;
        }
        n.put("card", c.getName());
        n.put("id", c.getId());
        if (c.getOwner() != null) {
            n.put("owner", seat(c.getOwner()));
        }
        if (c.isCommander()) {
            n.put("commander", true);
        }
        // Forge's effects (a regeneration shield, "may play" from Intet) sit in the command zone but are no cards
        if (c.isImmutable() && !c.isEmblem()) {
            n.put("effect", true);
        }
        if (c.getCurrentState() != null && c.getCurrentState().isLand()) {
            n.put("land", true);
        }
        return n;
    }

    private int seat(PlayerView pv) {
        return pv == null ? -1 : seatOrMinus(pv.getId());
    }

    private int seatOrMinus(int playerId) {
        Integer s = seatByPlayerId.get(playerId);
        return s == null ? -1 : s;
    }
}
