import gzip
import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine

from app.cards.scryfall import CardIndex, read_cards, sync_aliases, sync_cards

CARDS = [
    {
        "object": "card",
        "id": "s1",
        "oracle_id": "o1",
        "name": "Sol Ring",
        "layout": "normal",
        "cmc": 1.0,
        "type_line": "Artifact",
        "color_identity": [],
        "legalities": {"commander": "legal", "duel": "banned"},
        "image_uris": {"normal": "https://example.invalid/sol.jpg"},
    },
    {
        "object": "card",
        "id": "s2",
        "oracle_id": "o2",
        "name": "Fire // Ice",
        "layout": "split",
        "cmc": 4.0,
        "type_line": "Instant // Instant",
        "color_identity": ["R", "U"],
        "legalities": {"commander": "legal"},
        "card_faces": [{"name": "Fire", "image_uris": {"normal": "x"}}, {"name": "Ice"}],
    },
    {
        "object": "card",
        "id": "t1",
        "oracle_id": "o3",
        "name": "Soldier",
        "layout": "token",
        "cmc": 0,
        "type_line": "Token Creature",
        "color_identity": ["W"],
        "legalities": {},
    },
]


def test_sync_into_database_and_lookup(tmp_path: Path) -> None:
    bulk = tmp_path / "oracle.json"
    bulk.write_text(json.dumps(CARDS))
    engine = create_engine(f"sqlite:///{tmp_path / 'cards.db'}")
    assert sync_cards(engine, bulk) == 2
    # a second sync updates in place
    CARDS[0]["legalities"] = {"commander": "banned"}
    bulk.write_text(json.dumps(CARDS))
    assert sync_cards(engine, bulk) == 2
    index = CardIndex.from_engine(engine)
    assert len(index) == 2
    sol = index.get("sol ring")
    assert sol is not None and sol.legality("commander") == "banned"
    fire = index.get("Fire")
    assert fire is not None and fire.color_identity == frozenset({"R", "U"})
    assert index.get("Soldier") is None


@pytest.mark.parametrize("fmt", ["array", "jsonl", "jsonl.gz", "array.gz", "jsonl-crlf"])
def test_read_cards_formats(tmp_path: Path, fmt: str) -> None:
    if fmt.startswith("array"):
        data = json.dumps(CARDS, indent=1).encode()
    else:
        sep = "\r\n" if fmt.endswith("crlf") else "\n"
        data = (sep.join(json.dumps(c) for c in CARDS) + sep + sep).encode()
    if fmt.endswith(".gz"):
        data = gzip.compress(data)
    f = tmp_path / "bulk"
    f.write_bytes(data)
    assert [c["name"] for c in read_cards(f)] == [c["name"] for c in CARDS]


def test_sync_from_jsonl(tmp_path: Path) -> None:
    bulk = tmp_path / "oracle-cards.jsonl.gz"
    bulk.write_bytes(gzip.compress("\n".join(json.dumps(c) for c in CARDS).encode()))
    engine = create_engine("sqlite://")
    assert sync_cards(engine, bulk) == 2


def test_read_cards_bad_line(tmp_path: Path) -> None:
    f = tmp_path / "bulk.jsonl"
    f.write_text(json.dumps(CARDS[0]) + "\n{oops\n")
    with pytest.raises(ValueError, match="line 2"):
        list(read_cards(f))


def test_read_cards_empty(tmp_path: Path) -> None:
    f = tmp_path / "empty"
    f.write_text("  \n")
    assert list(read_cards(f)) == []


def test_aliases_from_renamed_printings(tmp_path: Path) -> None:
    """Secret Lair renames (``flavor_name``, also on a face) become aliases of the oracle name (KI-F13)."""
    oracle = tmp_path / "oracle.json"
    oracle.write_text(json.dumps(CARDS))
    printings = [
        {**CARDS[0], "id": "p1", "flavor_name": "Ring of Power"},
        {**CARDS[0], "id": "p2", "flavor_name": "Sol Ring"},  # same as the oracle name: ignored
        {
            **CARDS[1],
            "id": "p3",
            "card_faces": [{"name": "Fire", "flavor_name": "Flame On"}, {"name": "Ice"}],
        },
        {**CARDS[2], "id": "p4", "flavor_name": "Token Alias"},  # tokens aren't deck cards
        {**CARDS[0], "id": "p5", "flavor_name": "Fire"},  # another card's name: ignored
    ]
    art = tmp_path / "unique-artwork.jsonl"
    art.write_text("\n".join(json.dumps(p) for p in printings) + "\n")
    engine = create_engine(f"sqlite:///{tmp_path / 'cards.db'}")
    sync_cards(engine, oracle)
    assert sync_aliases(engine, art) == 2
    assert sync_aliases(engine, art) == 2  # a resync replaces them
    index = CardIndex.from_engine(engine)
    assert index.get("Ring of Power") is None  # Forge wouldn't know it
    assert index.canonical("ring of power") == "Sol Ring"
    assert index.canonical("Flame On") == "Fire // Ice"
    assert index.canonical("Fire") == "Fire"
    assert index.canonical("Token Alias") is None and index.canonical("Nope") is None


def test_index_without_alias_table(tmp_path: Path) -> None:
    """Before migration 0004 there's no alias table; lookups still work."""
    oracle = tmp_path / "oracle.json"
    oracle.write_text(json.dumps(CARDS))
    engine = create_engine(f"sqlite:///{tmp_path / 'cards.db'}")
    sync_cards(engine, oracle)
    index = CardIndex.from_engine(engine)
    assert index.get("Sol Ring") is not None and index.alias_of("Ring of Power") is None
