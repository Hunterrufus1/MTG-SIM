"""The per-game data the stats work on, built from a bridge result.

Everything here is keyed by deck *slot* (the deck's position in the run), not by seat, because seats
rotate across a batch.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

WIN_TYPES = ("combat", "commander_damage", "noncombat", "alt_win", "poison", "mill", "concede")
# When several players go out at once, the most specific cause names the win.
_PRIORITY = {
    "alt_win": 0,
    "commander_damage": 1,
    "poison": 2,
    "mill": 3,
    "combat": 4,
    "noncombat": 5,
    "concede": 6,
}


@dataclass(frozen=True)
class PlayerSummary:
    slot: int
    seat: int
    mulligans: int
    won: bool
    final_life: int
    commander_casts: int = 0
    damage_dealt: int = 0
    elimination_round: int | None = None
    elimination_order: int | None = None
    elimination_cause: str | None = None  # Forge GameLossReason name
    last_loss_combat: bool = False
    eliminated_by_slot: int | None = None
    # the deck's listed combos (deck hints) this player assembled: (cards, round first assembled)
    combos: tuple[tuple[tuple[str, ...], int], ...] = ()


@dataclass(frozen=True)
class GameSummary:
    index: int
    seed: int
    seat_order: tuple[int, ...]  # seat -> slot
    end_reason: str  # win, draw, turn_cap, timeout, event_limit, error
    winner_slot: int | None
    win_round: int | None
    rounds: int
    duration_ms: int
    players: tuple[PlayerSummary, ...] = field(default_factory=tuple)
    win_type: str | None = None
    win_condition: str | None = None

    @property
    def is_draw(self) -> bool:
        return self.winner_slot is None

    def player(self, slot: int) -> PlayerSummary:
        for p in self.players:
            if p.slot == slot:
                return p
        raise KeyError(slot)


def elimination_type(cause: str | None, last_loss_combat: bool) -> str | None:
    """Map a Forge loss reason to our win-type vocabulary."""
    return {
        "CommanderDamage": "commander_damage",
        "Poisoned": "poison",
        "Milled": "mill",
        "Conceded": "concede",
        "SpellEffect": "alt_win",
        "LifeReachedZero": "combat" if last_loss_combat else "noncombat",
    }.get(cause or "")


def win_type(result: dict[str, Any]) -> str | None:
    """How the winner won: the cause of the last elimination (ties go to the most specific cause)."""
    if result.get("winner_seat") is None:
        return None
    players = result.get("players", [])
    winner = next((p for p in players if p.get("won")), None)
    if (winner is not None and winner.get("alt_win_source")) or result.get(
        "win_condition"
    ) == "WinsGameSpellEffect":
        return "alt_win"
    out = [p for p in players if p.get("elimination_order")]
    if not out:
        return None
    last = max(p["elimination_order"] for p in out)
    last_round = next(p["elimination_round"] for p in out if p["elimination_order"] == last)
    finals = [p for p in out if p.get("elimination_round") == last_round]
    types = [
        t
        for p in finals
        if (t := elimination_type(p.get("elimination_cause"), p.get("last_loss_combat", False)))
    ]
    if not types:
        return None
    return min(types, key=lambda t: _PRIORITY.get(t, 99))


def summarize(index: int, result: dict[str, Any]) -> GameSummary:
    seat_order = tuple(int(s) for s in result["seat_order"])
    players = []
    for p in result["players"]:
        by_seat = p.get("eliminated_by_seat")
        players.append(
            PlayerSummary(
                slot=int(p["slot"]),
                seat=int(p["seat"]),
                mulligans=int(p.get("mulligans", 0)),
                won=bool(p.get("won", False)),
                final_life=int(p.get("final_life", 0)),
                commander_casts=int(p.get("commander_casts", 0)),
                damage_dealt=int(p.get("damage_dealt", 0)),
                elimination_round=p.get("elimination_round"),
                elimination_order=p.get("elimination_order"),
                elimination_cause=p.get("elimination_cause"),
                last_loss_combat=bool(p.get("last_loss_combat", False)),
                eliminated_by_slot=None if by_seat is None else seat_order[int(by_seat)],
                combos=tuple(
                    (tuple(str(c) for c in a.get("cards", [])), int(a.get("round", 0)))
                    for a in p.get("combos_assembled", [])
                ),
            )
        )
    return GameSummary(
        index=index,
        seed=int(result["seed"]),
        seat_order=seat_order,
        end_reason=str(result["end_reason"]),
        winner_slot=result.get("winner_slot"),
        win_round=result.get("win_round"),
        rounds=int(result.get("rounds", 0)),
        duration_ms=int(result.get("duration_ms", 0)),
        players=tuple(sorted(players, key=lambda x: x.seat)),
        win_type=win_type(result),
        win_condition=result.get("win_condition"),
    )
