"""A deck's AI blind spots: cards the simulator's AI can't play, or rarely casts when it draws them.

Two lists, shown on the deck page so the owner can swap the cards or read the deck's results with them in
mind:

- ``unplayable``: Forge marks the card's script ``AI:RemoveDeck:All`` (see ``app.cards.forge_ai``).
- ``rarely_cast``: across the deck's past runs, the AI drew the card in at least ``MIN_DRAWN`` games and
  cast it in at most ``MAX_CAST_SHARE`` of them. Instants are left out (holding one up is often right),
  and so are lands (played, one a turn, not cast) and cards already in the first list.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

MIN_DRAWN = 10
MAX_CAST_SHARE = 0.25


@dataclass(frozen=True)
class CardRuns:
    """One card's totals over a deck's runs."""

    card: str
    games_drawn: int
    games_cast: int


def total(rows: Iterable[tuple[str, int, int]]) -> list[CardRuns]:
    """Adds up (card, games drawn, games cast) rows from several runs."""
    drawn: dict[str, int] = {}
    cast: dict[str, int] = {}
    for card, d, c in rows:
        drawn[card] = drawn.get(card, 0) + d
        cast[card] = cast.get(card, 0) + c
    return [CardRuns(k, drawn[k], cast[k]) for k in drawn]


def rarely_cast(
    cards: Iterable[CardRuns], skip: Iterable[str] = (), type_lines: Mapping[str, str] | None = None
) -> list[dict[str, Any]]:
    """Cards drawn in MIN_DRAWN+ games and cast in at most MAX_CAST_SHARE of them, least cast first."""
    skipped = set(skip)
    types = type_lines or {}
    out: list[dict[str, Any]] = []
    for c in cards:
        type_line = types.get(c.card, "")
        if c.card in skipped or c.games_drawn < MIN_DRAWN or "Instant" in type_line:
            continue
        if "Land" in type_line.split(" // ")[0]:
            continue
        share = c.games_cast / c.games_drawn
        if share <= MAX_CAST_SHARE:
            out.append(
                {
                    "card": c.card,
                    "games_drawn": c.games_drawn,
                    "games_cast": c.games_cast,
                    "cast_share": round(share, 3),
                }
            )
    out.sort(key=lambda r: (r["cast_share"], -r["games_drawn"], r["card"]))
    return out
