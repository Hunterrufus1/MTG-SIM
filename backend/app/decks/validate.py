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
            v.errors.append(f"unknown card: {name}")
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
            v.errors.append(f"unknown card: {name}")
            continue
        if (
            qty > 1
            and name not in BASIC_OK
            and name not in ANY_NUMBER
            and not name.startswith("Snow-Covered")
        ):
            v.errors.append(f"{name}: {qty} copies; singleton allows 1")
        if fmt is not None and info.legality(fmt) == "banned":
            v.errors.append(f"{name} is banned ({banned_list} list)")
        if color_identity_check and not info.color_identity <= identity:
            extra = "".join(sorted(info.color_identity - identity))
            v.errors.append(f"{name} is outside the commander's colour identity ({extra})")
    return v
