package mtgsim.bridge;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

/**
 * Rules for one game. Banned list and colour identity are checked by the backend before a run,
 * so they are not here. Field names match the backend's JSON.
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public final class RulesConfig {
    @JsonProperty("starting_life")
    public int startingLife = 40;

    /** Damage from one commander that makes a player lose; 0 turns the rule off. */
    @JsonProperty("commander_damage")
    public int commanderDamage = 21;

    /** Null keeps Forge's default: free in multiplayer, not in 1v1. */
    @JsonProperty("first_mulligan_free")
    public Boolean firstMulliganFree = null;

    /**
     * Round cap. The game is a draw when round {@code turnCap} begins (the starting player's
     * turnCap-th turn), so turnCap - 1 full rounds are played. 0 means no cap.
     */
    @JsonProperty("turn_cap")
    public int turnCap = 25;

    /** CPU-time limit per game (wall clock: 3 times this), a guard against engine hangs. The game ends as a draw. */
    @JsonProperty("max_seconds")
    public int maxSeconds = 600;

    /**
     * CPU-time limit between two game actions (wall clock: 3 times this): a game in which nothing has happened for
     * this long (EventLogger.isAction) is stuck (an AI loop or a Forge hang) and ends as a draw, instead of waiting
     * out max_seconds. A long turn on a big board is fine as long as it keeps moving. 0 turns it off.
     */
    @JsonProperty("max_action_seconds")
    public int maxActionSeconds = 45;

    /** Guard against loops: the game ends as a draw after this many logged events. */
    @JsonProperty("max_events")
    public int maxEvents = 200_000;

    /** Forge's Monte Carlo look-ahead (AiController's flat MC search). Off by default: it is slower. */
    @JsonProperty("ai_flat_mc")
    public boolean aiFlatMc = false;

    /** Deck slots that get the look-ahead whatever ai_flat_mc says (Forge's per-player override): a one-seat test. */
    @JsonProperty("ai_flat_mc_slots")
    public java.util.List<Integer> aiFlatMcSlots = new java.util.ArrayList<>();

    /** Our threat score (Forge patch 0005) for whom to attack, what to remove and what to counter. On by default. */
    @JsonProperty("ai_threat_scoring")
    public boolean aiThreatScoring = true;

    /**
     * Our crack-back check (Forge patch 0006): every opponent's next attack added up. Off by default: the benchmark
     * showed no gain (bad attacks +1.0 per 100 turns, within noise); see docs/forge-notes.md.
     */
    @JsonProperty("ai_crack_back")
    public boolean aiCrackBack = false;

    /** Commander opening hands kept by lands and a plan (Forge patch 0007), not the 60 card archetype rules. */
    @JsonProperty("ai_commander_mulligan")
    public boolean aiCommanderMulligan = true;

    /**
     * Sorcery-speed spells before instant-speed interaction, counterspell mana kept up (Forge patch 0008). Off by
     * default: the AI casts far more instants on opponents' turns with it, but the benchmark showed no gain (wizards
     * won 7.5% of games against 12% without it, bad attacks +0.5 per 100 turns); see docs/forge-notes.md.
     */
    @JsonProperty("ai_spell_timing")
    public boolean aiSpellTiming = false;

    /**
     * Look-ahead tuned for a pod (Forge patch 0009): opponents' boards and hands weigh as their average, and a tribal
     * commander no longer makes the deck aggro. Only changes play when look-ahead is on, apart from the cards a
     * mulligan puts on the bottom.
     */
    @JsonProperty("ai_pod_lookahead")
    public boolean aiPodLookahead = true;

    /**
     * A Commander storm turn (Forge patch 0017): a deck with storm cards and rituals keeps them for one big turn, and
     * storm damage goes at a player once it adds up. A deck with the storm theme always plays this way.
     */
    @JsonProperty("ai_storm_plan")
    public boolean aiStormPlan = true;

    /**
     * Creatures, artifacts and enchantments Forge's card scripts mark AI:RemoveDeck:All are cast like other cards
     * (Forge patch 0018); without it the AI never casts them.
     */
    @JsonProperty("ai_flagged_permanents")
    public boolean aiFlaggedPermanents = true;

    /**
     * Windfall with an empty hand and Past in Flames with spells to cast again (both marked AI:RemoveDeck:All) are
     * cast (Forge patch 0020); without it the AI never casts them.
     */
    @JsonProperty("ai_flagged_spells")
    public boolean aiFlaggedSpells = true;

    /**
     * Spells whose own Forge AI never says yes, cast by rules of their own: Creative Technique, Surge to Victory
     * (Forge patch 0022).
     */
    @JsonProperty("ai_card_logic")
    public boolean aiCardLogic = true;

    /**
     * Sacrifice creatures to an outlet (Goblin Bombardment, Viscera Seer with Zulaport Cutthroat) when the damage and
     * death drains kill an opponent (Forge patch 0019).
     */
    @JsonProperty("ai_sacrifice_finish")
    public boolean aiSacrificeFinish = true;

    /**
     * Activate abilities sized by the permanent their cost sacrifices (Jarad, Golgari Lich Lord; Brion Stoutarm; Bosh,
     * Iron Golem) when the trade gains (Forge patch 0023).
     */
    @JsonProperty("ai_paid_cost_abilities")
    public boolean aiPaidCostAbilities = true;

    /**
     * Spare creature tokens block when the damage they stop is worth more than they are, at any life total (Forge
     * patch 0042). Forge alone chump blocks only when combat would leave the player under about 4 life.
     */
    @JsonProperty("ai_token_blocks")
    public boolean aiTokenBlocks = true;

    /** Deck slots that get ai_token_blocks; empty means every deck. For measuring one deck's gain in a game. */
    @JsonProperty("ai_token_blocks_slots")
    public java.util.List<Integer> aiTokenBlocksSlots = new java.util.ArrayList<>();

    /**
     * The AI answers cards that win the game by themselves, by how close they are (Forge patch 0043), and "can't lose"
     * cards (patch 0045).
     */
    @JsonProperty("ai_alt_wins")
    public boolean aiAltWins = true;

    /** Removal counts the lifelink a permanent gives its controller's other creatures (Forge patch 0046). */
    @JsonProperty("ai_lifelink_sources")
    public boolean aiLifelinkSources = true;

    /**
     * Seconds the AI may think per decision; past that it passes and the game goes on. Forge's default is 5; a
     * deadline that fires changes the game, so batches use a large value to stay deterministic under load. It must
     * stay well under max_action_seconds, or a slow decision ends the game instead of being cut short.
     */
    @JsonProperty("ai_timeout_s")
    public int aiTimeoutSeconds = 30;

    /**
     * A run of at least this many identical triggers (Scute Swarm's landfall on a board of Scutes) resolves without
     * a round of priority between them: players can still respond before the first one. Each round of priority asks
     * every AI what it would cast, which on a big board is most of a turn's time. 0 turns it off.
     */
    @JsonProperty("ai_trigger_batch")
    public int aiTriggerBatch = 4;

    /**
     * A player who controls this many permanents gets no more tokens. Not a game rule: Scute Swarm and other token
     * doublers grow without bound, every new token re-checks the whole board, and a turn past a few hundred copies
     * never finishes (the game would end as a timeout draw). The result counts the tokens not made. 0 turns it off.
     */
    @JsonProperty("token_cap")
    public int tokenCap = 300;

    /**
     * While a run of batched triggers (ai_trigger_batch) resolves, apply static abilities once at the end of the run
     * instead of after every trigger and every token. Tokens made in the run get static effects (anthems, granted
     * abilities) only when the run ends.
     */
    @JsonProperty("batch_statics_once")
    public boolean batchStaticsOnce = true;

    public void validate() {
        if (startingLife < 1) {
            throw new IllegalArgumentException("starting_life must be at least 1");
        }
        if (commanderDamage < 0) {
            throw new IllegalArgumentException("commander_damage must be 0 (off) or more");
        }
        if (turnCap < 0 || turnCap == 1) {
            throw new IllegalArgumentException("turn_cap must be 0 (none) or at least 2");
        }
        if (maxActionSeconds < 0) {
            throw new IllegalArgumentException("max_action_seconds must be 0 (off) or more");
        }
        if (tokenCap < 0) {
            throw new IllegalArgumentException("token_cap must be 0 (off) or more");
        }
        if (aiTriggerBatch < 0 || aiTriggerBatch == 1) {
            throw new IllegalArgumentException("ai_trigger_batch must be 0 (off) or at least 2");
        }
        if (maxSeconds < 1 || maxEvents < 1 || aiTimeoutSeconds < 1) {
            throw new IllegalArgumentException("max_seconds, max_events and ai_timeout_s must be positive");
        }
    }
}
