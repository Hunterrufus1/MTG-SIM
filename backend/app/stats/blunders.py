"""Heuristic blunder detector over one game's event log.

These are cheap signals, not proofs. They ignore colours of mana, combat tricks, flash blockers,
evasion and protection, so expect some false positives; they are for comparing AI versions and
archetypes on the same pod, where those errors roughly cancel.

Detected (per turn of the player at fault):
- ``missed_lethal``: before combat the player had untapped, non-sick creatures whose total power
  was at least an opponent's life, that opponent had no untapped creatures, and the player didn't
  attack that opponent with at least that much power.
- ``unused_mana``: at the end step the player had a sorcery-speed spell in hand with mana value at
  or below their untapped land count, after setting aside mana for the most expensive instant or
  flash card they could cast (mana held up for interaction is not a blunder).
- ``bad_attack``: an attacker was blocked and died in combat while none of its blockers died.

Not yet detected (planned): removal aimed at the weakest opponent while another has a lethal board.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

Event = dict[str, Any]
KINDS = ("missed_lethal", "unused_mana", "bad_attack")
_COMBAT_PHASES = {"combat_declare_blockers", "combat_first_strike_damage", "combat_damage", "combat_end"}


@dataclass
class GameBlunders:
    by_seat: dict[int, Counter[str]] = field(default_factory=dict)
    turns_by_seat: Counter[int] = field(default_factory=Counter)
    examples: list[dict[str, Any]] = field(default_factory=list)

    def add(self, seat: int, kind: str, turn: int, detail: str) -> None:
        self.by_seat.setdefault(seat, Counter())[kind] += 1
        if len(self.examples) < 50:
            self.examples.append({"seat": seat, "kind": kind, "turn": turn, "detail": detail})


def _player(board: list[dict[str, Any]], seat: int) -> dict[str, Any] | None:
    return next((p for p in board if p["seat"] == seat), None)


def held_up(hand: Sequence[dict[str, Any]], mana: int) -> int:
    """Mana a player may fairly keep open: the cost of the dearest instant or flash card they can cast."""
    costs = [h["cmc"] for h in hand if not h["land"] and h["instant_speed"] and 0 < h["cmc"] <= mana]
    return max(costs, default=0)


def detect(events: Iterable[Event]) -> GameBlunders:
    out = GameBlunders()
    pending_lethal: dict[int, tuple[int, int]] = {}  # target seat -> (life, active seat) this combat
    attacked_power: Counter[int] = Counter()
    attackers: dict[int, int] = {}  # card id -> attacking seat
    blocked_by: dict[int, list[int]] = {}  # attacker id -> blocker ids
    died_in_combat: set[int] = set()
    power_of: dict[int, int] = {}
    turn = 0
    active = -1

    def close_combat() -> None:
        for target, (life, seat) in pending_lethal.items():
            if attacked_power[target] < life:
                out.add(seat, "missed_lethal", turn, f"seat {target} at {life} life had no blockers")
        for att, blockers in blocked_by.items():
            if att in died_in_combat and blockers and not any(b in died_in_combat for b in blockers):
                out.add(
                    attackers.get(att, active), "bad_attack", turn, f"attacker {att} died, blockers lived"
                )
        pending_lethal.clear()
        attacked_power.clear()
        attackers.clear()
        blocked_by.clear()
        died_in_combat.clear()

    for ev in events:
        kind = ev.get("type")
        if kind == "turn_start":
            close_combat()
            turn = int(ev.get("turn", turn))
            active = int(ev["seat"])
            out.turns_by_seat[active] += 1
        elif kind == "combat_snapshot":
            close_combat()
            board = ev.get("board", [])
            me = _player(board, active)
            if me is None:
                continue
            ready = [c for c in me["creatures"] if not c["tapped"] and not c["sick"] and c["power"] > 0]
            for c in me["creatures"]:
                power_of[c["id"]] = c["power"]
            power = sum(c["power"] for c in ready)
            life = ev.get("state", {}).get("life", [])
            for opp in board:
                s = opp["seat"]
                if s == active or s >= len(life):
                    continue
                blockers = [c for c in opp["creatures"] if not c["tapped"]]
                if not blockers and 0 < life[s] <= power:
                    pending_lethal[s] = (life[s], active)
        elif kind == "attack":
            for a in ev.get("attackers", []):
                cid = a.get("card", {}).get("id")
                if cid is None:
                    continue
                attackers[cid] = int(ev.get("seat", active))
                if "defender_seat" in a:
                    attacked_power[int(a["defender_seat"])] += power_of.get(cid, 0)
        elif kind == "block":
            for b in ev.get("blocks", []):
                att = b.get("attacker", {}).get("id")
                blk = b.get("blocker", {}).get("id")
                if att is not None and blk is not None:
                    blocked_by.setdefault(att, []).append(blk)
        elif kind == "zone_change":
            if (
                ev.get("from") == "Battlefield"
                and ev.get("to") == "Graveyard"
                and ev.get("phase") in _COMBAT_PHASES
            ):
                cid = ev.get("card", {}).get("id")
                if cid is not None:
                    died_in_combat.add(cid)
        elif kind == "end_step_snapshot":
            close_combat()
            me = _player(ev.get("board", []), active)
            if me is None:
                continue
            mana = me["untapped_lands"]
            spare = mana - held_up(me["hand"], mana)
            castable = [
                h for h in me["hand"] if not h["land"] and not h["instant_speed"] and 0 < h["cmc"] <= spare
            ]
            if castable:
                best = max(castable, key=lambda h: h["cmc"])
                held = f", {mana - spare} held up" if spare < mana else ""
                out.add(
                    active,
                    "unused_mana",
                    turn,
                    f"{mana} untapped lands{held}, held {best['card']} ({best['cmc']})",
                )
        elif kind == "game_end":
            close_combat()
    return out


def per_100_turns(games: Sequence[tuple[Sequence[int], GameBlunders]], slots: int) -> list[dict[str, Any]]:
    """Blunders per 100 turns for each deck slot. Each item pairs a game's seat order with its blunders."""
    totals = [Counter[str]() for _ in range(slots)]
    turns = [0] * slots
    for seat_order, gb in games:
        for seat, slot in enumerate(seat_order):
            turns[slot] += gb.turns_by_seat.get(seat, 0)
            totals[slot].update(gb.by_seat.get(seat, Counter()))
    result = []
    for s in range(slots):
        t = turns[s]
        rates = {k: (100 * totals[s][k] / t if t else None) for k in KINDS}
        total = sum(totals[s].values())
        result.append(
            {
                "turns": t,
                "counts": {k: totals[s][k] for k in KINDS},
                "per_100_turns": rates,
                "total_per_100_turns": 100 * total / t if t else None,
            }
        )
    return result
