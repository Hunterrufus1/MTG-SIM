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
