"""The full run report, shared by the CLI and the workers, plus JSON round-trips for per-game data."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from app.stats.blunders import GameBlunders, per_100_turns
from app.stats.cards import CardRow, CardUsage, card_impact, card_win_rates
from app.stats.core import report, to_plain
from app.stats.model import GameSummary


def full_report(
    games: Sequence[GameSummary],
    deck_names: Sequence[str],
    seat_note: str | None,
    blunders: Sequence[tuple[Sequence[int], GameBlunders]],
    usage: Sequence[tuple[GameSummary, CardUsage]],
    with_cards: bool = True,
    combos: Sequence[Sequence[Sequence[str]]] | None = None,
) -> tuple[dict[str, Any], list[list[CardRow]]]:
    """The report dict and the card rows it was built from (empty when ``with_cards`` is off). ``combos`` are
    each deck's listed combos (deck hints), for the combo stat."""
    slots = len(deck_names)
    rep = report(games, deck_names, seat_note, combos)
    rep["blunders"] = per_100_turns(blunders, slots)
    rows: list[list[CardRow]] = []
    if with_cards:
        rows = card_win_rates(usage, slots)
        rep["card_win_rate"] = [[to_plain(asdict(r)) for r in deck_rows] for deck_rows in rows]
        rep["card_impact"] = [
            card_impact(deck_rows, rep["win_rate"][i]["rate"]) for i, deck_rows in enumerate(rows)
        ]
    return rep, rows


def usage_to_json(u: CardUsage) -> dict[str, Any]:
    return {
        "drawn": {str(k): sorted(v) for k, v in u.drawn.items()},
        "cast": {str(k): sorted(v) for k, v in u.cast.items()},
    }


def usage_from_json(d: dict[str, Any]) -> CardUsage:
    return CardUsage(
        drawn={int(k): set(v) for k, v in (d.get("drawn") or {}).items()},
        cast={int(k): set(v) for k, v in (d.get("cast") or {}).items()},
    )


def blunders_to_json(b: GameBlunders) -> dict[str, Any]:
    return {
        "by_seat": {str(k): dict(v) for k, v in b.by_seat.items()},
        "turns_by_seat": {str(k): v for k, v in b.turns_by_seat.items()},
        "examples": b.examples,
    }


def blunders_from_json(d: dict[str, Any]) -> GameBlunders:
    return GameBlunders(
        by_seat={int(k): Counter(v) for k, v in (d.get("by_seat") or {}).items()},
        turns_by_seat=Counter({int(k): int(v) for k, v in (d.get("turns_by_seat") or {}).items()}),
        examples=list(d.get("examples") or []),
    )
