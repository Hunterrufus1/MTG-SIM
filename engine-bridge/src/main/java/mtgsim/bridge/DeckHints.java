package mtgsim.bridge;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import forge.game.Game;
import forge.game.card.Card;
import forge.game.player.Player;

/**
 * How the deck's owner says it should be played: up to two themes and tags on single cards.
 *
 * <p>Both work through the per-card AI settings Forge's card scripts already use (SVars), so they change play with
 * look-ahead off too: a card that fits a theme or is tagged "cast early" is tried earlier ({@code AIPriorityModifier},
 * {@code PlayMain1}; a land so tagged is played before the deck's other lands, {@code PlayLandFirst}, patch 0040), a "key card" is valued higher ({@code AIEvaluationModifier}) and never discarded by choice, a
 * "keep" card is not discarded by choice ({@code DoNotDiscardIfAble}), "sacrifice first" marks fodder
 * ({@code SacMe}), "blink" is what the deck's blink spells pick first ({@code BlinkMe}, read by
 * forge/patches/0013), and "don't blink" is never blinked by choice ({@code DontBlink}, patch 0031), and
 * "tutor" is what the deck's tutors, fetch lands and other library searches take first ({@code TutorFor}, patch 0039).
 * Themes Forge's commander plan knows are also handed to it (FLAT_MC_COMMANDER_STRATEGIES), which
 * the look-ahead scores boards by.
 *
 * <p>Combos (two or more cards that win together) go on the Forge deck as its {@code Combos} AI hint (patch 0033):
 * the AI puts one together once its other cards are in play or in hand and the mana pays for the rest this turn,
 * tutors fetch the missing card, and the look-ahead scores an assembled combo like the ones it knows; once it is on
 * the table the AI goes round its loop while each round gains something (patch 0034). Their cards are also never
 * discarded by choice.
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public final class DeckHints {
    public List<String> themes = new ArrayList<>();
    /** Card name to tags. */
    public Map<String, List<String>> cards = new LinkedHashMap<>();
    /** Combos: each the names of the cards that make it (two to {@link #MAX_COMBO_CARDS}). */
    public List<List<String>> combos = new ArrayList<>();

    public static final int MAX_COMBOS = 20;
    public static final int MIN_COMBO_CARDS = 2;
    /** A sanity cap: Forge's combo code (patches 0033, 0034) takes a combo of any size. */
    public static final int MAX_COMBO_CARDS = 10;

    public static final int MAX_THEMES = 2;
    public static final List<String> TAGS = List.of("cast_early", "key", "keep", "sacrifice_first", "blink", "no_blink",
            "tutor");

    /** An enters trigger in rules text: "when this creature enters", "whenever another creature you control enters". */
    static final java.util.regex.Pattern ENTERS_TRIGGER = java.util.regex.Pattern.compile("\\bwhen(ever)? [^.]*?\\benters\\b");

    /** Theme to the words in a card's rules text that make the card part of it. Tribal is by creature type instead. */
    static final Map<String, List<String>> THEME_TEXT = new LinkedHashMap<>();
    /** Themes Forge's commander plan has, under its own names. */
    static final Map<String, String> FORGE_STRATEGY = new HashMap<>();

    static {
        THEME_TEXT.put("tokens", List.of("create", "token", "populate"));
        THEME_TEXT.put("counters", List.of("+1/+1 counter", "proliferate"));
        THEME_TEXT.put("reanimator", List.of("from your graveyard", "graveyard to the battlefield", "mill",
                "return target creature card"));
        THEME_TEXT.put("storm", List.of("storm", "whenever you cast", "copy target instant", "costs {1} less"));
        THEME_TEXT.put("voltron", List.of("equip", "equipped creature", "enchant creature", "enchanted creature",
                "double strike"));
        THEME_TEXT.put("aristocrats", List.of("sacrifice", "dies", "each opponent loses"));
        THEME_TEXT.put("spellslinger", List.of("instant or sorcery", "instant and sorcery", "magecraft",
                "whenever you cast"));
        THEME_TEXT.put("landfall", List.of("landfall", "land enters", "additional land", "basic land card"));
        THEME_TEXT.put("artifacts", List.of("artifact", "treasure"));
        THEME_TEXT.put("tribal", List.of());
        THEME_TEXT.put("stax", List.of("can't cast", "can't attack", "don't untap", "doesn't untap", "players can't"));
        THEME_TEXT.put("discard", List.of("discard"));
        THEME_TEXT.put("lifegain", List.of("gain life", "gains life", "you gain", "lifelink"));
        // blink spells, and creatures with an enters trigger worth blinking ("When Mulldrifter enters, ...")
        THEME_TEXT.put("blink", List.of("return it to the battlefield", "return that card to the battlefield",
                "return those cards to the battlefield", "return them to the battlefield",
                "return the exiled card", "return each card exiled", "flicker"));

        FORGE_STRATEGY.put("tokens", "TOKENS");
        FORGE_STRATEGY.put("counters", "COUNTERS");
        FORGE_STRATEGY.put("reanimator", "GRAVEYARD");
        FORGE_STRATEGY.put("voltron", "VOLTRON");
        FORGE_STRATEGY.put("aristocrats", "ARISTOCRATS");
        FORGE_STRATEGY.put("spellslinger", "SPELLSLINGER");
        FORGE_STRATEGY.put("landfall", "LANDFALL");
        FORGE_STRATEGY.put("artifacts", "ARTIFACTS");
        FORGE_STRATEGY.put("tribal", "TRIBAL");
        FORGE_STRATEGY.put("stax", "STAX");
    }

    /** Priority added to a card that fits a theme, and to a card tagged "cast early" (creatures get +1, Forge's scale). */
    static final int THEME_PRIORITY = 3;
    static final int CAST_EARLY_PRIORITY = 5;
    /** Added to a key creature's value (a vanilla 2/2 is worth about 150 to Forge's creature evaluator). */
    static final int KEY_VALUE = 100;
    static final String SAC_FIRST = "6";
    /** Set on a card once its hints are on it (Forge drops it with the rest when the card changes zone). */
    static final String MARK = "MtgsimHinted";

    /** Rejects unknown themes and tags. */
    void validate() {
        if (themes.size() > MAX_THEMES) {
            throw new IllegalArgumentException("at most " + MAX_THEMES + " themes");
        }
        for (String t : themes) {
            if (!THEME_TEXT.containsKey(t)) {
                throw new IllegalArgumentException("unknown theme " + t + "; use one of " + THEME_TEXT.keySet());
            }
        }
        for (Map.Entry<String, List<String>> e : cards.entrySet()) {
            for (String tag : e.getValue()) {
                if (!TAGS.contains(tag)) {
                    throw new IllegalArgumentException("unknown tag " + tag + " on " + e.getKey() + "; use one of " + TAGS);
                }
            }
            if (e.getValue().contains("blink") && e.getValue().contains("no_blink")) {
                throw new IllegalArgumentException(e.getKey() + " can't be tagged both blink and no_blink");
            }
        }
        if (combos.size() > MAX_COMBOS) {
            throw new IllegalArgumentException("at most " + MAX_COMBOS + " combos");
        }
        for (List<String> combo : combos) {
            if (combo.size() < MIN_COMBO_CARDS || combo.size() > MAX_COMBO_CARDS
                    || new java.util.HashSet<>(combo).size() != combo.size()) {
                throw new IllegalArgumentException("a combo is " + MIN_COMBO_CARDS + " to " + MAX_COMBO_CARDS
                        + " different cards: " + combo);
            }
            for (String name : combo) {
                if (name == null || name.isBlank() || name.contains(";;") || name.contains("&&")) {
                    throw new IllegalArgumentException("not a card name in a combo: " + name);
                }
            }
        }
    }

    boolean isEmpty() {
        return themes.isEmpty() && cards.values().stream().allMatch(List::isEmpty) && combos.isEmpty();
    }

    /**
     * The deck's combos as Forge's {@code Combos} deck AI hint (forge/patches/0033): cards joined by " && ", combos by
     * " ;; ", each name as Forge knows the card ({@code forgeName}). Null when there are none.
     */
    String combosHint(java.util.function.UnaryOperator<String> forgeName) {
        List<String> out = new ArrayList<>();
        for (List<String> combo : combos) {
            List<String> names = new ArrayList<>();
            for (String n : combo) {
                String f = forgeName.apply(n);
                names.add(f == null ? n : f);
            }
            out.add(String.join(" && ", names));
        }
        return out.isEmpty() ? null : String.join(" ;; ", out);
    }

    /** Puts the combos on the Forge deck (its AI hints), where the AI reads them. */
    void putCombosOn(forge.deck.Deck deck, java.util.function.UnaryOperator<String> forgeName) {
        String hint = combosHint(forgeName);
        if (hint != null) {
            deck.setAiHint("Combos", hint);
            comboCards = new java.util.HashSet<>();
            for (List<String> combo : combos) {
                for (String n : combo) {
                    comboCards.add(n);
                    String f = forgeName.apply(n);
                    if (f != null) {
                        comboCards.add(f);
                    }
                }
            }
        }
    }

    /** The names of the combos' cards, as the deck and as Forge name them (set by {@link #putCombosOn}). */
    private Set<String> comboCards = Set.of();

    /** Forge's names for the themes its commander plan knows, comma separated, or null when there are none. */
    String forgeStrategies() {
        List<String> out = new ArrayList<>();
        for (String t : themes) {
            String s = FORGE_STRATEGY.get(t);
            if (s != null) {
                out.add(s);
            }
        }
        return out.isEmpty() ? null : String.join(",", out);
    }

    /** Whether a card with this rules text (any case) and these creature types fits the theme. */
    static boolean fits(String theme, String text, Set<String> types, Set<String> tribe) {
        if (theme.equals("tribal")) {
            return types.stream().anyMatch(tribe::contains);
        }
        String t = text.toLowerCase(Locale.ROOT);
        if (theme.equals("blink") && ENTERS_TRIGGER.matcher(t).find()) {
            return true;
        }
        for (String w : THEME_TEXT.getOrDefault(theme, List.of())) {
            if (t.contains(w)) {
                return true;
            }
        }
        return false;
    }

    /** Puts the hints on the player's cards. Runs once, when the game starts (before mulligans). */
    void apply(Player p) {
        Game game = p.getGame();
        for (Card c : game.getCardsInGame()) {
            if (c.getOwner() == p) {
                applyTo(c);
            }
        }
    }

    /** The commanders' creature types, read once (the tribal theme). */
    private Set<String> tribe;

    /**
     * Puts the hints on one card. Idempotent: it starts from the card script's own settings, so calling it again on
     * a card that already has them changes nothing.
     */
    void applyTo(Card c) {
        if (c.isToken() || c.getPaperCard() == null) {
            return;
        }
        if (tribe == null) {
            tribe = new java.util.HashSet<>();
            for (Card cmd : c.getOwner().getCommanders()) {
                tribe.addAll(cmd.getType().getCreatureTypes());
            }
        }
        if (c.hasSVar(MARK)) {
            return; // already hinted in this zone
        }
        c.setSVar(MARK, "TRUE");
        int priority = 0;
        if (!c.isLand()) {
            for (String theme : themes) {
                if (fits(theme, c.getOracleText(), c.getType().getCreatureTypes(), tribe)) {
                    priority += THEME_PRIORITY;
                    break;
                }
            }
        }
        List<String> tags = tagsOf(c.getPaperCard().getName());
        if (tags.contains("cast_early")) {
            priority += CAST_EARLY_PRIORITY;
            c.setSVar("PlayMain1", "ALWAYS");
            // a land drop is chosen apart from spells; a spell with a land on its back is still meant to be cast
            if (c.isLand()) {
                c.setSVar("PlayLandFirst", "TRUE");
            }
        }
        if (priority != 0) {
            c.setSVar("AIPriorityModifier", String.valueOf(intSVar(c, "AIPriorityModifier") + priority));
        }
        if (tags.contains("key")) {
            // a script's own formula (not a plain number) is left as it is
            if (!c.hasSVar("AIEvaluationModifier") || isInt(c.getSVar("AIEvaluationModifier"))) {
                c.setSVar("AIEvaluationModifier", String.valueOf(intSVar(c, "AIEvaluationModifier") + KEY_VALUE));
            }
            c.setSVar("DoNotDiscardIfAble", "TRUE");
        }
        if (tags.contains("keep") || comboCards.contains(c.getName())) {
            c.setSVar("DoNotDiscardIfAble", "TRUE");
        }
        if (tags.contains("sacrifice_first")) {
            c.setSVar("SacMe", SAC_FIRST);
        }
        if (tags.contains("blink")) {
            c.setSVar("BlinkMe", "TRUE");
        }
        if (tags.contains("no_blink")) {
            c.setSVar("DontBlink", "TRUE");
        }
        if (tags.contains("tutor")) {
            c.setSVar("TutorFor", "TRUE");
        }
    }

    /**
     * The tags of a card by Forge's name for it. The deck names a two-faced card "Front // Back"; Forge names it by its
     * front face, except for split cards.
     */
    List<String> tagsOf(String forgeName) {
        List<String> exact = cards.get(forgeName);
        if (exact != null) {
            return exact;
        }
        String front = forgeName + " // ";
        for (Map.Entry<String, List<String>> e : cards.entrySet()) {
            if (e.getKey().startsWith(front)) {
                return e.getValue();
            }
        }
        return List.of();
    }

    private static boolean isInt(String v) {
        return v != null && v.trim().matches("-?\\d+");
    }

    /** A card script's own number for the setting (0 when unset or not a plain number), so hints add to it. */
    private static int intSVar(Card c, String name) {
        if (!c.hasSVar(name)) {
            return 0;
        }
        try {
            return Integer.parseInt(c.getSVar(name).trim());
        } catch (NumberFormatException e) {
            return 0;
        }
    }
}
