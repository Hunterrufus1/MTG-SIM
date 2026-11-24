from app.cards.scryfall import CardIndex, to_row
from app.decks.parser import parse_decklist
from app.decks.validate import validate_deck


def card(
    name: str, ci: list[str], type_line: str = "Creature", commander: str = "legal", duel: str = "legal"
) -> dict:
    return {
        "id": name,
        "oracle_id": "o-" + name,
        "name": name,
        "layout": "normal",
        "color_identity": ci,
        "type_line": type_line,
        "cmc": 1,
        "legalities": {"commander": commander, "duel": duel},
    }


INDEX = CardIndex.from_scryfall_json(
    [
        card("Lathril, Blade of the Elves", ["B", "G"], "Legendary Creature — Elf Noble"),
        card("Forest", [], "Basic Land — Forest"),
        card("Llanowar Elves", ["G"]),
        card("Counterspell", ["U"], "Instant"),
        card("Sol Ring", [], "Artifact", duel="banned"),
        card("Primeval Titan", ["G"], commander="banned"),
        {
            "id": "t",
            "oracle_id": "tok",
            "name": "Elf Warrior",
            "layout": "token",
            "color_identity": ["G"],
            "type_line": "Token",
            "cmc": 0,
            "legalities": {},
        },
    ]
)


def deck(extra: str, forests: int) -> str:
    return f"Commander\n1 Lathril, Blade of the Elves\nDeck\n{forests} Forest\n1 Llanowar Elves\n{extra}"


def test_valid_deck() -> None:
    v = validate_deck(parse_decklist(deck("1 Sol Ring\n", 97)), INDEX)
    assert v.ok, v.errors


def test_colour_identity_and_size() -> None:
    v = validate_deck(parse_decklist(deck("1 Counterspell\n", 90)), INDEX)
    assert any("colour identity" in e for e in v.errors)
    assert any("needs 100" in e for e in v.errors)
    v2 = validate_deck(parse_decklist(deck("1 Counterspell\n", 97)), INDEX, color_identity_check=False)
    assert v2.ok, v2.errors


def test_banned_lists() -> None:
    text = deck("1 Primeval Titan\n1 Sol Ring\n", 96)
    official = validate_deck(parse_decklist(text), INDEX, "official")
    assert [e for e in official.errors if "banned" in e] == ["Primeval Titan is banned (official list)"]
    duel = validate_deck(parse_decklist(text), INDEX, "duel")
    assert [e for e in duel.errors if "banned" in e] == ["Sol Ring is banned (duel list)"]
    assert validate_deck(parse_decklist(text), INDEX, "none").ok


def test_singleton_and_unknown() -> None:
    v = validate_deck(parse_decklist(deck("2 Llanowar Elves\n1 Not A Card\n", 95)), INDEX)
    assert any("singleton" in e for e in v.errors)
    assert any(e == "unknown card: Not A Card" for e in v.errors)


def test_tokens_are_not_cards() -> None:
    assert INDEX.get("Elf Warrior") is None
    assert to_row({"layout": "token", "oracle_id": "x", "id": "y", "name": "T"}) is None


def test_front_face_lookup() -> None:
    idx = CardIndex.from_scryfall_json([card("Fire // Ice", ["U", "R"], "Instant // Instant")])
    assert idx.get("fire") is not None
    assert idx.get("Fire // Ice") is not None


def test_renamed_printing_unconverted_gets_a_clear_error() -> None:
    """An older saved deck still holding a Secret Lair name points at the oracle name (KI-F13)."""
    sol = {**card("Sol Ring", [], "Artifact"), "flavor_name": "Ring of Power"}
    idx = CardIndex.from_scryfall_json(
        [card("Lathril, Blade of the Elves", ["B", "G"], "Legendary Creature"), sol]
    )
    deck = parse_decklist("Commander\n1 Lathril, Blade of the Elves\nDeck\n1 Ring of Power\n")
    errors = validate_deck(deck, idx, deck_size=2).errors
    assert errors == [
        "Ring of Power is a renamed printing of Sol Ring; edit and save the deck to use the oracle name"
    ]
