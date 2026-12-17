"""Core run statistics. Every function is pure: games in, numbers out.

Rules (from the plan): draws count as games, not wins; every rate carries a 95% interval.
Covers win rate, win turn, seat, win type, elimination order, who eliminates whom, pairwise
significance, mulligans, game length and draw rate. Card win rates and card impact are in ``cards.py``.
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
SHOWN_FROM = {"by_seat": 100, "eliminations": 100, "significance": 100}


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


def who_eliminates_whom(games: Sequence[GameSummary], slots: int) -> list[list[Rate]]:
    """matrix[a][b]: share of games in which deck a eliminated deck b (a == b is always 0).

    "Eliminated" is credited to the controller of the last damage source to hit the player, so drains
    and poison aren't attributed yet (see docs/known-issues.md).
    """
    n = len(games)
    counts = [[0] * slots for _ in range(slots)]
    for g in games:
        for p in g.players:
            if p.eliminated_by_slot is not None and p.eliminated_by_slot != p.slot:
                counts[p.eliminated_by_slot][p.slot] += 1
    return [[wilson(counts[a][b], n) for b in range(slots)] for a in range(slots)]


def _normal_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2))


def significance(games: Sequence[GameSummary], slots: int) -> list[dict[str, Any]]:
    """Pairwise test of win rates for every pair of decks, two-sided, p < 0.05.

    The decks share the same games, so their win counts aren't independent: in each game at most one
    of them wins. The test uses the multinomial variance of the difference,
    Var(p_a - p_b) = (p_a + p_b - (p_a - p_b)^2) / n, instead of the textbook two-sample formula,
    which assumes independent samples. ``p_holm`` is the Holm-adjusted p-value over all pairs.
    """
    n = len(games)
    wins = [sum(1 for g in games if g.winner_slot == s) for s in range(slots)]
    pairs: list[dict[str, Any]] = []
    for a in range(slots):
        for b in range(a + 1, slots):
            pa, pb = (wins[a] / n, wins[b] / n) if n else (0.0, 0.0)
            diff = pa - pb
            var = (pa + pb - diff * diff) / n if n else 0.0
            p = 1.0 if var <= 0 else min(1.0, 2 * _normal_sf(abs(diff) / math.sqrt(var)))
            pairs.append({"a": a, "b": b, "diff": diff, "p": p})
    order = sorted(range(len(pairs)), key=lambda i: pairs[i]["p"])
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pairs) - rank) * pairs[i]["p"]))
        pairs[i]["p_holm"] = running
    for pr in pairs:
        pr["significant"] = pr["p"] < 0.05
        pr["significant_holm"] = pr["p_holm"] < 0.05
    return pairs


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


def combo_stats(
    games: Sequence[GameSummary], listed: Sequence[Sequence[Sequence[str]]]
) -> list[list[dict[str, Any]]]:
    """Per deck, per listed combo (deck hints): the share of games it was assembled in, the round it was
    first assembled in, and the deck's win rate in games with and without it. A combo is the same in any
    card order."""
    out: list[list[dict[str, Any]]] = []
    for slot, combos in enumerate(listed):
        rows: list[dict[str, Any]] = []
        for combo in combos:
            key = frozenset(combo)
            rounds: list[int] = []
            won_with = won_without = 0
            for g in games:
                p = next((x for x in g.players if x.slot == slot), None)
                if p is None:
                    continue
                r = next((rnd for cards, rnd in p.combos if frozenset(cards) == key), None)
                if r is not None:
                    rounds.append(r)
                    won_with += g.winner_slot == slot
                else:
                    won_without += g.winner_slot == slot
            n = len(games)
            rows.append(
                {
                    "cards": list(combo),
                    "assembled": wilson(len(rounds), n),
                    "round": _dist(rounds),
                    "win_rate_assembled": wilson(won_with, len(rounds)),
                    "win_rate_not_assembled": wilson(won_without, n - len(rounds)),
                }
            )
        out.append(rows)
    return out


def report(
    games: Sequence[GameSummary],
    deck_names: Sequence[str],
    seat_note: str | None = None,
    combos: Sequence[Sequence[Sequence[str]]] | None = None,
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
    if combos and any(combos):
        rep["combos"] = combo_stats(games, combos)
    if players > 2:
        rep["elimination_order"] = elimination_order(games, slots)
    if n >= SHOWN_FROM["by_seat"]:
        rep["by_seat"] = by_seat(games, slots)
    if n >= SHOWN_FROM["eliminations"]:
        rep["who_eliminates_whom"] = who_eliminates_whom(games, slots)
    if n >= SHOWN_FROM["significance"]:
        rep["significance"] = significance(games, slots)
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
