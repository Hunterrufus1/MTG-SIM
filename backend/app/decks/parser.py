"""Parse pasted Commander decklists.

Accepts the common text formats:

- ``1 Sol Ring`` / ``1x Sol Ring`` / ``Sol Ring`` (quantity 1)
- set and collector suffixes: ``1 Sol Ring (C21) 263``, ``1 Sol Ring [C21]``, ``1 Sol Ring|C21``
- foil and tag suffixes from Moxfield/Archidekt exports: ``*F*``, ``#Ramp``, ``^Tag^``
- section headers: ``Commander``, ``Commander:``, ``// Commander``, ``[commander]``, ``Deck``,
  ``Mainboard``, ``Sideboard``, ``Maybeboard``, Forge ``.dck`` sections
- inline commander markers: ``1 Atraxa, Praetors' Voice *CMDR*``

Card names are not checked here; resolving them against the card database is a separate step.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_SECTION_ALIASES = {
    "commander": "commander",
    "commanders": "commander",
    "command zone": "commander",
    "deck": "main",
    "main": "main",
    "mainboard": "main",
    "main deck": "main",
    "sideboard": "ignore",
    "maybeboard": "ignore",
    "considering": "ignore",
    "tokens": "ignore",
    "metadata": "metadata",
}

_LINE = re.compile(r"^(?:(?P<qty>\d+)\s*x?\s+)?(?P<name>.+?)$", re.IGNORECASE)
_SUFFIXES = [
    re.compile(r"\s+\*CMDR\*\s*$", re.IGNORECASE),
    re.compile(r"\s+\*[A-Z]\*\s*$"),  # *F* foil, *E* etched
    re.compile(r"\s+#\S.*$"),  # #Tag
    re.compile(r"\s+\^[^^]*\^\s*$"),  # ^Tag^
    re.compile(r"\s+\([A-Z0-9]{2,6}\)(?:\s+[A-Za-z0-9-]+★?)?\s*$"),  # (SET) 123
    re.compile(r"\s+\[[A-Z0-9]{2,6}\](?:\s+[A-Za-z0-9-]+)?\s*$"),  # [SET]
    re.compile(r"\|[A-Z0-9]{2,6}(?:\|\d+)?\s*$"),  # Forge Name|SET|art
    re.compile(r"\+$"),  # Forge foil marker (no card name ends in +)
]
_HEADER = re.compile(r"^\s*(?://\s*|\[)?(?P<h>[A-Za-z ]+?)(?:\])?\s*:?\s*(?:\(\d+\))?\s*$")


@dataclass
class DeckLine:
    name: str
    qty: int
    line_no: int


@dataclass
class ParsedDeck:
    name: str = "Deck"
    commanders: list[str] = field(default_factory=list)
    cards: list[DeckLine] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    archetype: str | None = None  # forced Forge deck type (deck hints); None lets Forge work it out
    hints: dict[str, Any] | None = None  # themes and card tags (deck hints) for the bridge

    @property
    def card_count(self) -> int:
        return len(self.commanders) + sum(c.qty for c in self.cards)

    def to_bridge(self) -> dict[str, object]:
        """The deck in the engine bridge's run_game format."""
        merged: dict[str, int] = {}
        for c in self.cards:
            merged[c.name] = merged.get(c.name, 0) + c.qty
        out: dict[str, object] = {
            "name": self.name,
            "commanders": list(self.commanders),
            "cards": [{"name": n, "qty": q} for n, q in merged.items()],
        }
        if self.archetype:
            out["archetype"] = self.archetype
        if self.hints:
            out["hints"] = self.hints
        return out


def _clean_name(raw: str) -> tuple[str, bool]:
    name = raw.strip()
    commander = bool(re.search(r"\*CMDR\*", name, re.IGNORECASE))
    changed = True
    while changed:
        changed = False
        for pat in _SUFFIXES:
            new = pat.sub("", name)
            if new != name:
                name = new.strip()
                changed = True
    # Split and double-faced cards: Scryfall uses "A // B" (the bridge maps a double-faced card to Forge's
    # front-face name); some exports use "A / B".
    if " / " in name and " // " not in name:
        name = name.replace(" / ", " // ")
    return name, commander


def _header(line: str) -> str | None:
    m = _HEADER.match(line)
    if not m:
        return None
    key = m.group("h").strip().lower()
    return _SECTION_ALIASES.get(key)


def parse_decklist(text: str, name: str = "Deck") -> ParsedDeck:
    """Parse a decklist. Lines that can't be read go to ``errors`` with their line number."""
    deck = ParsedDeck(name=name)
    section = "main"
    saw_commander_section = False
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#") and not line[1:2].isdigit():
            continue
        if section == "metadata" and "=" in line:
            key, _, value = line.partition("=")
            if key.strip().lower() == "name":
                deck.name = value.strip() or deck.name
            continue
        header = _header(line)
        if header is not None and not re.match(r"^\d", line):
            section = header
            if header == "commander":
                saw_commander_section = True
            continue
        if line.startswith("//"):
            continue
        if section == "ignore":
            continue
        m = _LINE.match(line)
        if not m:
            deck.errors.append(f"line {line_no}: can't read '{raw.strip()}'")
            continue
        qty = int(m.group("qty")) if m.group("qty") else 1
        card, inline_cmdr = _clean_name(m.group("name"))
        if not card:
            deck.errors.append(f"line {line_no}: no card name in '{raw.strip()}'")
            continue
        if qty < 1:
            deck.errors.append(f"line {line_no}: quantity must be at least 1")
            continue
        if section == "commander" or inline_cmdr:
            if qty != 1:
                deck.errors.append(f"line {line_no}: a commander must have quantity 1")
            deck.commanders.append(card)
        else:
            deck.cards.append(DeckLine(card, qty, line_no))

    if not deck.commanders and not saw_commander_section and deck.cards:
        # Many exports put the commander alone after a blank line at the end. Use that only when it is
        # unambiguous: the list ends with a block of one or two single cards after a blank line.
        lines = [ln.strip() for ln in text.strip().splitlines()]
        if "" in lines:
            last_block = lines[len(lines) - lines[::-1].index("") :]
            if 1 <= len(last_block) <= 2 and len(deck.cards) > len(last_block):
                tail = deck.cards[-len(last_block) :]
                if all(c.qty == 1 for c in tail):
                    deck.commanders = [c.name for c in tail]
                    deck.cards = deck.cards[: -len(last_block)]
    if not deck.commanders:
        deck.errors.append("no commander found: add a 'Commander' section or mark it with *CMDR*")
    if len(deck.commanders) > 2:
        deck.errors.append(f"{len(deck.commanders)} commanders listed; at most 2 (partners)")
    return deck
