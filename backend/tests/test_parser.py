from app.decks.parser import parse_decklist

MOXFIELD = """Commander
1 Lathril, Blade of the Elves (KHC) 2

Deck
1 Sol Ring (C21) 263
1x Llanowar Elves *F*
30 Forest
1 Elvish Mystic #Ramp
Sideboard
1 Swords to Plowshares
"""


def test_sections_and_suffixes() -> None:
    d = parse_decklist(MOXFIELD, name="Elves")
    assert d.commanders == ["Lathril, Blade of the Elves"]
    assert [(c.name, c.qty) for c in d.cards] == [
        ("Sol Ring", 1),
        ("Llanowar Elves", 1),
        ("Forest", 30),
        ("Elvish Mystic", 1),
    ]
    assert d.card_count == 34
    assert "Swords to Plowshares" not in [c.name for c in d.cards]
    assert d.errors == []


def test_inline_cmdr_marker() -> None:
    d = parse_decklist("1 Atraxa, Praetors' Voice *CMDR*\n1 Sol Ring\n")
    assert d.commanders == ["Atraxa, Praetors' Voice"]
    assert [c.name for c in d.cards] == ["Sol Ring"]


def test_forge_dck() -> None:
    text = (
        "[metadata]\nName=Elven Empire\n[commander]\n1 Lathril, Blade of the Elves|KHC\n"
        "[main]\n1 Sol Ring|KHC\n2 Forest|KHM|1\n"
    )
    d = parse_decklist(text)
    assert d.name == "Elven Empire"
    assert d.commanders == ["Lathril, Blade of the Elves"]
    assert [(c.name, c.qty) for c in d.cards] == [("Sol Ring", 1), ("Forest", 2)]


def test_trailing_commander_block() -> None:
    d = parse_decklist("1 Sol Ring\n1 Forest\n1 Island\n\n1 Kenrith, the Returned King\n")
    assert d.commanders == ["Kenrith, the Returned King"]
    assert len(d.cards) == 3


def test_partners_and_errors() -> None:
    d = parse_decklist("Commander:\n1 Thrasios, Triton Hero\n1 Tymna the Weaver\n2 Kraum, Ludevic's Opus\n")
    assert len(d.commanders) == 3
    assert any("quantity 1" in e for e in d.errors)
    assert any("at most 2" in e for e in d.errors)


def test_no_commander_is_an_error() -> None:
    d = parse_decklist("1 Sol Ring\n1 Forest\n")
    assert any("no commander" in e for e in d.errors)


def test_split_card_single_slash() -> None:
    d = parse_decklist("Commander\n1 Kenrith, the Returned King\nDeck\n1 Fire / Ice\n")
    assert d.cards[0].name == "Fire // Ice"


def test_to_bridge_merges_duplicates() -> None:
    d = parse_decklist("Commander\n1 Kenrith, the Returned King\nDeck\n10 Forest\n5 Forest\n")
    assert d.to_bridge()["cards"] == [{"name": "Forest", "qty": 15}]


def test_forge_foil_marker() -> None:
    d = parse_decklist("[commander]\n1 Lathril, Blade of the Elves+|KHC\n[main]\n1 Sol Ring+\n")
    assert d.commanders == ["Lathril, Blade of the Elves"]
    assert d.cards[0].name == "Sol Ring"
