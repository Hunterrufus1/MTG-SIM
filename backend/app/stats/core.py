"""Core run statistics. Every function is pure: games in, numbers out.

Rules (from the plan): draws count as games, not wins; every rate carries a 95% interval.
Phase 1 covers win rate, win turn, seat, win type, elimination order, mulligans, game length and
draw rate. Pairwise significance, who-eliminates-whom and card impact come later.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from app.stats.model import WIN_TYPES, GameSummary

Z95 = 1.959963984540054
ROUGH_BELOW = 100  # games; reports below this carry a "rough read only" banner
SHOWN_FROM = {"by_seat": 100}


@dataclass(frozen=True)
class Rate:
    successes: int
    trials: int
    rate: float
    low: float
    high: float


def wilson(successes: int, trials: int, z: float = Z95) -> Rate:
    """Wilson score interval. With no trials the rate is 0 and the interval is the whole [0, 1]."""
    if trials < 0 or successes < 0 or successes > trials:
        raise ValueError("need 0 <= successes <= trials")
    if trials == 0:
        return Rate(0, 0, 0.0, 0.0, 1.0)
    p = successes / trials
    denom = 1 + z * z / trials
    centre = (p + z * z / (2 * trials)) / denom
    half = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / denom
    return Rate(successes, trials, p, max(0.0, centre - half), min(1.0, centre + half))


def win_rates(games: Sequence[GameSummary], slots: int) -> list[Rate]:
    n = len(games)
    return [wilson(sum(1 for g in games if g.winner_slot == s), n) for s in range(slots)]


def draw_rate(games: Sequence[GameSummary]) -> Rate:
    return wilson(sum(1 for g in games if g.is_draw), len(games))


@dataclass(frozen=True)
class Distribution:
    count: int
    mean: float | None
    median: float | None
    histogram: dict[int, int]


def _dist(values: Sequence[int]) -> Distribution:
    if not values:
        return Distribution(0, None, None, {})
    return Distribution(
        len(values),
        statistics.fmean(values),
        float(statistics.median(values)),
        dict(sorted(Counter(values).items())),
    )


def win_turns(games: Sequence[GameSummary], slots: int) -> dict[str, Any]:
    """Round of the win, overall and per deck. Rounds count each player's turn once."""
    wins = [g for g in games if g.winner_slot is not None and g.win_round is not None]
    return {
        "all": _dist([g.win_round for g in wins if g.win_round is not None]),
        "by_slot": [
            _dist([g.win_round for g in wins if g.winner_slot == s and g.win_round is not None])
            for s in range(slots)
        ],
    }


def by_seat(games: Sequence[GameSummary], slots: int) -> dict[str, Any]:
    """Win rate per deck per seat, and how the first seat does overall against the expected rate."""
    players = len(games[0].seat_order) if games else slots
    table: list[list[Rate]] = []
    for s in range(slots):
        row = []
        for seat in range(players):
            in_seat = [g for g in games if g.seat_order[seat] == s]
            row.append(wilson(sum(1 for g in in_seat if g.winner_slot == s), len(in_seat)))
        table.append(row)
    first = wilson(
        sum(1 for g in games if g.winner_slot is not None and g.seat_order[0] == g.winner_slot), len(games)
    )
    return {
        "table": table,
        "first_seat": first,
        "first_seat_advantage": first.rate - 1 / players if games else 0.0,
    }


def win_types(games: Sequence[GameSummary]) -> dict[str, Rate]:
    wins = [g for g in games if g.winner_slot is not None]
    counts = Counter(g.win_type or "unknown" for g in wins)
    keys = list(WIN_TYPES) + (["unknown"] if counts.get("unknown") else [])
    return {k: wilson(counts.get(k, 0), len(wins)) for k in keys}


def elimination_order(games: Sequence[GameSummary], slots: int) -> list[dict[str, Rate]]:
    """For each deck, how often it went out 1st, 2nd, 3rd... (out of all games)."""
    players = len(games[0].seat_order) if games else slots
    result = []
    for s in range(slots):
        orders = Counter(
            p.elimination_order for g in games for p in g.players if p.slot == s and p.elimination_order
        )
        result.append({f"out_{k}": wilson(orders.get(k, 0), len(games)) for k in range(1, players)})
    return result


def mulligans(games: Sequence[GameSummary], slots: int) -> list[dict[str, Any]]:
    out = []
    for s in range(slots):
        m = [p.mulligans for g in games for p in g.players if p.slot == s]
        out.append(
            {
                "mean": statistics.fmean(m) if m else None,
                "keep_7": wilson(sum(1 for x in m if x == 0), len(m)),
            }
        )
    return out


def game_length(games: Sequence[GameSummary]) -> dict[str, float | None]:
    if not games:
        return {"mean_rounds": None, "mean_seconds": None}
    return {
        "mean_rounds": statistics.fmean(g.rounds for g in games),
        "mean_seconds": statistics.fmean(g.duration_ms for g in games) / 1000,
    }


def report(
    games: Sequence[GameSummary], deck_names: Sequence[str], seat_note: str | None = None
) -> dict[str, Any]:
    """The run report as plain data (dataclasses turned into dicts)."""
    slots = len(deck_names)
    players = len(games[0].seat_order) if games else slots
    n = len(games)
    rep: dict[str, Any] = {
        "games": n,
        "players": players,
        "decks": list(deck_names),
        "rough": n < ROUGH_BELOW,
        "seat_note": seat_note,
        "expected_win_rate": 1 / players,
        "win_rate": win_rates(games, slots),
        "draw_rate": draw_rate(games),
        "end_reasons": dict(Counter(g.end_reason for g in games)),
        "win_turn": win_turns(games, slots),
        "win_type": win_types(games),
        "mulligans": mulligans(games, slots),
        "game_length": game_length(games),
    }
    if players > 2:
        rep["elimination_order"] = elimination_order(games, slots)
    if n >= SHOWN_FROM["by_seat"]:
        rep["by_seat"] = by_seat(games, slots)
    plain: dict[str, Any] = to_plain(rep)
    return plain


def to_plain(x: Any) -> Any:
    if isinstance(x, Rate | Distribution):
        return to_plain(asdict(x))
    if isinstance(x, dict):
        return {str(k): to_plain(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [to_plain(v) for v in x]
    return x
