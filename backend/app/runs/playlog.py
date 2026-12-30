"""A readable, public-only play log of one game, built from its stored event log.

The raw event log includes every player's hand (draws, tutors, the AI snapshots), so it never leaves the
server. This module keeps only what every player at the table would have seen, through a whitelist:
anything not handled here is dropped. Drawn cards and cards moved to or within hidden zones are never
named.
"""

from __future__ import annotations

import gzip
import json
import re
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

Event = dict[str, Any]

# Zone moves that show the card to everyone, and how to say them. Moves into or within hidden zones
# (hand, library, face-down exile) are left out.
_PUBLIC_MOVES: dict[tuple[str | None, str], str | None] = {
    ("Battlefield", "Graveyard"): "{card} goes to the graveyard",
    ("Battlefield", "Exile"): "{card} is exiled",
    ("Battlefield", "Hand"): "{card} returns to its owner's hand",
    ("Battlefield", "Library"): "{card} is put into its owner's library",
    ("Battlefield", "Command"): "{card} returns to the command zone",
    ("Graveyard", "Battlefield"): "{card} returns to the battlefield from the graveyard",
    ("Graveyard", "Hand"): "{card} returns to hand from the graveyard",
    ("Graveyard", "Exile"): "{card} is exiled from the graveyard",
    ("Graveyard", "Command"): "{card} returns to the command zone",
    ("Exile", "Battlefield"): "{card} enters the battlefield from exile",
    ("Library", "Battlefield"): "{card} enters the battlefield from the library",
    ("Library", "Graveyard"): "{card} is milled",
    ("Hand", "Graveyard"): "{card} is discarded",
    ("Stack", "Graveyard"): None,  # a resolved instant or sorcery; already covered by the cast
    ("Stack", "Exile"): "{card} is exiled from the stack",
    (None, "Battlefield"): "{card} is created",
}


def is_effect(c: dict[str, Any], frm: str | None, to: str) -> bool:
    """Whether a moved object is one of Forge's effects rather than a card. The bridge marks them
    (``effect``); older logs only show them being created in the command zone, where no real card starts
    (commanders are there from the start, with no event). Emblems are kept: they belong in that zone."""
    if c.get("effect"):
        return True
    name = str(c.get("card", ""))
    if name.endswith("'s Effect"):
        return True
    return frm is None and to == "Command" and not c.get("commander") and not name.startswith("Emblem")


_CAUSES = {
    "LifeReachedZero": "life reached 0",
    "CommanderDamage": "21 commander damage",
    "Milled": "drew from an empty library",
    "Poisoned": "10 poison counters",
    "Conceded": "conceded",
    "SpellEffect": "a card's effect",
}


def read_events(path: Path) -> Iterator[Event]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def _card(c: Any) -> str:
    if isinstance(c, dict):
        return str(c.get("card", "a card"))
    return "a card"


def _caster(e: Event) -> Any:
    """The seat that cast or activated: the event's ``seat``, else (older logs) the source card's owner."""
    seat = e.get("seat")
    return seat if isinstance(seat, int) else (e.get("source") or {}).get("owner")


def _ability_text(text: str) -> str:
    text = re.sub(r"\s*\[[^\]]*\]?", "", text or "").strip()
    return text if len(text) <= 160 else text[:157].rstrip() + "…"


class _Log:
    def __init__(self, names: list[str]):
        self.names = names
        self.at = -1  # position of the event being turned into lines; replay.py pairs lines with board states
        self.turns: list[dict[str, Any]] = []
        self._start("setup", 0, None, None)

    def who(self, seat: Any) -> str:
        if isinstance(seat, int) and 0 <= seat < len(self.names):
            return self.names[seat]
        return "someone"

    def _start(self, kind: str, rnd: int, active: int | None, life: list[int] | None) -> None:
        self.turns.append({"kind": kind, "round": rnd, "active": active, "life": life, "lines": []})

    def turn(self, e: Event) -> None:
        life = (e.get("state") or {}).get("life")
        self._start("turn", int(e.get("turn", 0)), e.get("seat"), list(life) if life else None)

    def add(self, text: str, seat: Any = None) -> None:
        line = {"seat": seat if isinstance(seat, int) else None, "text": text, "at": self.at}
        self.turns[-1]["lines"].append(line)


def public_log(events: Iterable[Event], names: list[str]) -> dict[str, Any]:
    """Turn the raw events of one game into public log lines, grouped by turn. ``names[seat]`` is the
    deck name in each seat."""
    out = build_log(events, names)
    for t in out["turns"]:
        for ln in t["lines"]:
            del ln["at"]
    return out


def build_log(events: Iterable[Event], names: list[str]) -> dict[str, Any]:
    """``public_log``, with each line's ``at``: the position in ``events`` of the event it describes."""
    log = _Log(names)
    last_draw = -1
    draws: dict[int, int] = {}
    pending: dict[int, int] = {}  # damage logged per seat since its last life change
    result: dict[str, Any] = {"winner_seat": None, "end_reason": None}

    def flush_draws() -> None:
        if draws:
            log.at = last_draw
        for seat, n in sorted(draws.items()):
            log.add(f"{log.who(seat)} draws {n} card{'s' if n != 1 else ''}", seat)
        draws.clear()

    for i, e in enumerate(events):
        kind = e.get("type")
        if kind == "draw":
            seat = e.get("seat")
            if isinstance(seat, int) and e.get("turn", 0) > 0:
                draws[seat] = draws.get(seat, 0) + 1
                last_draw = i
            continue
        flush_draws()
        log.at = i

        if kind == "game_start":
            life = (e.get("state") or {}).get("life")
            log.turns[-1]["life"] = list(life) if life else None
            log.add(f"{log.who(e.get('starting_seat'))} goes first. Everyone draws an opening hand.")
        elif kind == "mulligan":
            log.add(f"{log.who(e.get('seat'))} mulligans", e.get("seat"))
        elif kind == "turn_start":
            pending.clear()
            log.turn(e)
        elif kind == "land_played":
            log.add(f"{log.who(e.get('seat'))} plays {_card(e.get('card'))}", e.get("seat"))
        elif kind == "spell_cast":
            src = e.get("source") or {}
            seat = _caster(e)
            text = f"{log.who(seat)} casts {_card(src)}"
            if src.get("commander"):
                text += " (commander)"
            if e.get("targets"):
                text += f", targeting {e['targets']}"
            log.add(text, seat)
        elif kind == "ability_activated":
            src = e.get("source") or {}
            ability = _ability_text(str(e.get("text", "")))
            text = f"{_card(src)}: {ability}" if ability else f"{_card(src)} uses an ability"
            if e.get("targets"):
                text += f" (targeting {e['targets']})"
            log.add(text, _caster(e))
        elif kind == "resolve":
            if e.get("fizzled"):
                log.add(f"{_card(e.get('source'))} is countered or has no legal targets")
        elif kind == "attack":
            by_target: dict[str, list[str]] = {}
            for a in e.get("attackers") or []:
                target = (
                    log.who(a["defender_seat"])
                    if "defender_seat" in a
                    else _card(a.get("defender_card"))
                    if "defender_card" in a
                    else "someone"
                )
                by_target.setdefault(target, []).append(_card(a.get("card")))
            for target, cards in by_target.items():
                log.add(f"{log.who(e.get('seat'))} attacks {target} with {', '.join(cards)}", e.get("seat"))
        elif kind == "block":
            for b in e.get("blocks") or []:
                log.add(f"{_card(b.get('blocker'))} blocks {_card(b.get('attacker'))}", e.get("seat"))
        elif kind == "damage":
            hit = (e.get("target") or {}).get("player")
            amount = int(e.get("amount", 0))
            how = "combat damage" if e.get("combat") else "damage"
            if e.get("phase") == "combat_first_strike_damage" and e.get("combat"):
                how = "first-strike combat damage"  # a step of its own, before regular damage
            log.add(f"{_card(e.get('source'))} deals {amount} {how} to {log.who(hit)}", hit)
            if isinstance(hit, int):
                pending[hit] = pending.get(hit, 0) + amount
        elif kind == "life_change":
            seat, old, new = e.get("seat"), int(e.get("from", 0)), int(e.get("to", 0))
            # a loss that equals the damage already logged for that seat needs no extra line
            explained = pending.pop(seat, 0) if isinstance(seat, int) else 0
            if new != old and old - new != explained:
                verb = "gains" if new > old else "loses"
                log.add(f"{log.who(seat)} {verb} {abs(new - old)} life ({old} → {new})", seat)
        elif kind == "zone_change":
            frm, to = e.get("from"), e.get("to")
            template = _PUBLIC_MOVES.get((str(frm) if frm else None, str(to)))
            card = e.get("card") or {}
            if template and not is_effect(card, str(frm) if frm else None, str(to)):
                text, seat = template.format(card=_card(card)), card.get("owner")
                # a permanent can enter under someone else's control (Tinybones, reanimating an
                # opponent's creature); the event's seat is the controller
                ctrl = e.get("seat")
                if to == "Battlefield" and isinstance(ctrl, int):
                    if ctrl != seat:
                        text += f" under the control of {log.who(ctrl)}"
                    seat = ctrl
                log.add(text, seat)
        elif kind == "control_change":
            seat = e.get("seat")
            log.add(f"{log.who(seat)} gains control of {_card(e.get('card'))}", seat)
        elif kind == "player_eliminated":
            seat = e.get("seat")
            cause = _CAUSES.get(str(e.get("cause")), str(e.get("cause", "")).lower())
            text = f"{log.who(seat)} is eliminated ({cause})"
            if isinstance(e.get("by_seat"), int) and e["by_seat"] != seat:
                text += f", last hit by {log.who(e['by_seat'])}"
            log.add(text, seat)
        elif kind == "game_end":
            result = {"winner_seat": e.get("winner_seat"), "end_reason": e.get("end_reason")}
            if isinstance(e.get("winner_seat"), int):
                log.add(f"{log.who(e['winner_seat'])} wins", e["winner_seat"])
            else:
                log.add(f"The game ends without a winner ({e.get('end_reason', 'draw')})")
        # everything else (AI snapshots, bridge warnings, unknown types) is dropped on purpose
    flush_draws()
    turns = [t for t in log.turns if t["lines"] or t["kind"] == "turn"]
    return {**result, "turns": turns}
