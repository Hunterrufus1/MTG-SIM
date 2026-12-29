"""Check a parsed deck against the run's rules before it reaches the engine.

Banned lists come from Scryfall's legalities: ``commander`` for the official list and ``duel`` for
Duel Commander. Forge doesn't ship a Duel Commander list, so the backend owns this check.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.cards.scryfall import CardIndex
from app.decks.parser import ParsedDeck

BANLISTS = {"official": "commander", "duel": "duel", "none": None}
BASIC_OK = {"Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes"}


def is_basic_land(name: str) -> bool:
    return name in BASIC_OK or name.startswith("Snow-Covered ")


ANY_NUMBER = {
    "Relentless Rats",
    "Shadowborn Apostle",
    "Persistent Petitioners",
    "Rat Colony",
    "Dragon's Approach",
    "Seven Dwarves",
    "Slime Against Humanity",
    "Templar Knight",
    "Hare Apparent",
    "Tempest Hawk",
    "Cid, Timeless Artificer",
    "Nazgûl",
}


def use_oracle_names(deck: ParsedDeck, cards: CardIndex) -> list[tuple[str, str]]:
    """Rewrite alternate printed names (Secret Lair and Universes Within renames) to oracle names, in
    place, since Forge only knows oracle names. Returns the ``(printed name, oracle name)`` pairs."""
    renamed: dict[str, str] = {}

    def fix(name: str) -> str:
        if cards.get(name) is not None:
            return name
        oracle = cards.alias_of(name)
        if oracle is None:
            return name
        renamed[name] = oracle
        return oracle

    deck.commanders = [fix(n) for n in deck.commanders]
    for line in deck.cards:
        line.name = fix(line.name)
    return sorted(renamed.items())


def _unknown(name: str, cards: CardIndex) -> str:
    oracle = cards.alias_of(name)
    if oracle is not None:
        return f"{name} is a renamed printing of {oracle}; edit and save the deck to use the oracle name"
    return f"unknown card: {name}"


@dataclass
class Validation:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_deck(
    deck: ParsedDeck,
    cards: CardIndex,
    banned_list: str = "official",
    color_identity_check: bool = True,
    deck_size: int = 100,
) -> Validation:
    v = Validation(errors=list(deck.errors))
    if banned_list not in BANLISTS:
        raise ValueError(f"unknown banned list {banned_list!r}")
    fmt = BANLISTS[banned_list]

    identity: set[str] = set()
    for name in deck.commanders:
        info = cards.get(name)
        if info is None:
            v.errors.append(_unknown(name, cards))
            continue
        identity |= info.color_identity
        if fmt is not None and info.legality(fmt) == "banned":
            v.errors.append(f"{name} is banned as a commander ({banned_list} list)")
        if "Legendary" not in info.type_line and "can be your commander" not in info.type_line:
            v.warnings.append(f"{name} is not a legendary creature; check it can be a commander")

    if deck.card_count != deck_size:
        v.errors.append(f"deck has {deck.card_count} cards including commanders; it needs {deck_size}")

    counts: dict[str, int] = {}
    for line in deck.cards:
        counts[line.name] = counts.get(line.name, 0) + line.qty
    for name, qty in counts.items():
        info = cards.get(name)
        if info is None:
            v.errors.append(_unknown(name, cards))
            continue
        if qty > 1 and not is_basic_land(name) and name not in ANY_NUMBER:
            v.errors.append(f"{name}: {qty} copies; singleton allows 1")
        if fmt is not None and info.legality(fmt) == "banned":
            v.errors.append(f"{name} is banned ({banned_list} list)")
        if color_identity_check and not info.color_identity <= identity:
            extra = "".join(sorted(info.color_identity - identity))
            v.errors.append(f"{name} is outside the commander's colour identity ({extra})")
    return v
