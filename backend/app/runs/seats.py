"""Seat rotation for batches.

Every deck should sit in every seat equally often, and (for 4 players) follow every other deck
equally often, so neither seat nor turn order skews the stats. A Williams design gives both: each
block of n games puts each deck in each seat once, and each ordered pair of neighbours appears once.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import count

# Rows are seat orders: row[seat] = deck slot. Seat 0 takes the first turn.
_WILLIAMS = {
    2: [[0, 1], [1, 0]],
    4: [[0, 1, 3, 2], [1, 2, 0, 3], [2, 3, 1, 0], [3, 0, 2, 1]],
}


@dataclass(frozen=True)
class SeatPlan:
    orders: list[list[int]]
    balanced: bool
    note: str | None


def seat_orders(players: int, games: int) -> SeatPlan:
    """Seat order for each game. ``balanced`` is False when games don't split evenly across seats."""
    if games < 1:
        raise ValueError("games must be at least 1")
    order = endless_seat_orders(players)
    orders = [next(order) for _ in range(games)]
    balanced = games % players == 0
    note = None
    if not balanced:
        note = (
            f"{games} games don't split evenly across {players} seats: some decks sat in the first seat "
            f"{games // players + 1} times and others {games // players}."
        )
    return SeatPlan(orders, balanced, note)


def endless_seat_orders(players: int) -> Iterator[list[int]]:
    """The same seat orders, game after game, for a run that doesn't know how many games it will play."""
    if players not in _WILLIAMS:
        raise ValueError("only 2 or 4 players are supported")
    base = _WILLIAMS[players]
    return (list(base[i % players]) for i in count())


def game_seed(run_seed: int, index: int) -> int:
    """A per-game seed from the run seed (SplitMix64), as a signed 64-bit int for Java."""
    z = (run_seed * 0x9E3779B97F4A7C15 + (index + 1) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    z ^= z >> 31
    return z - (1 << 64) if z >= (1 << 63) else z
