package mtgsim.bridge;

import java.util.ArrayList;
import java.util.List;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

/** A deck as the backend sends it: card names only, resolved against Forge's card database. */
@JsonIgnoreProperties(ignoreUnknown = true)
public final class DeckSpec {
    public String name = "Deck";
    public List<String> commanders = new ArrayList<>();
    public List<Entry> cards = new ArrayList<>();
    /**
     * Forces Forge's read of the deck (its FLAT_MC_DECK_PLAN setting): aggro, burn, control, combo, ramp, lands or
     * midrange. Null or empty lets Forge work it out.
     */
    public String archetype;
    /** Themes and card tags from the deck's owner; null or empty changes nothing. */
    public DeckHints hints;

    static final List<String> ARCHETYPES =
            List.of("aggro", "burn", "control", "combo", "ramp", "lands", "midrange");

    /** The forced archetype, lower case, or null. */
    String forcedArchetype() {
        if (archetype == null || archetype.isBlank()) {
            return null;
        }
        String a = archetype.trim().toLowerCase(java.util.Locale.ROOT);
        if (!ARCHETYPES.contains(a)) {
            throw new IllegalArgumentException("unknown archetype " + archetype + "; use one of " + ARCHETYPES);
        }
        return a;
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public static final class Entry {
        public String name;
        public int qty = 1;

        public Entry() {
        }

        public Entry(String name, int qty) {
            this.name = name;
            this.qty = qty;
        }
    }
}
