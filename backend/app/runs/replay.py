"""The board at every step of one game, rebuilt from its stored event log, for the replay viewer.

Each step is one line of the public play log (``playlog.py``) with the board as it stood after that line:
life, commander damage, the stack, and each seat's battlefield, graveyard, exile, command zone and hand.
Like the play log, it only names what every player could see. Hands are a count unless the caller passes
``hands=True``, which the API allows only for the run's owner. Cards that go face down (into exile from a
library or hand) keep their names hidden until they turn face up in a public zone.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.runs.playlog import Event, build_log, is_effect

PUBLIC = ("Battlefield", "Graveyard", "Exile", "Command")
_PT = re.compile(r"Creature\b.*?(\d+|\*)\s*/\s*(\d+|\*)")


class _Board:
    def __init__(self, seats: int, commanders: Sequence[Sequence[str]], hands: bool):
        self.hands = hands
        self.cards: dict[int, dict[str, Any]] = {}
        self.zones: list[dict[str, list[int]]] = [
            {"bf": [], "gy": [], "ex": [], "cz": [], "hand": []} for _ in range(seats)
        ]
        self.stack: list[int] = []
        self.life: list[int] = []
        self.cmdr: dict[str, int] = {}
        self.out: set[int] = set()
        self.tapped: set[int] = set()
        self.attacking: set[int] = set()
        self.power: dict[int, int] = {}
        # current power/toughness ("3/2") and counters ({"-1/-1": 1}) of permanents, from card_stats events
        # and the snapshots; counters, pumps and static abilities (base toughness 1) all show here
        self.pt: dict[int, str] = {}
        self.counters: dict[int, dict[str, int]] = {}
        # each player's threat score at the start of the turn (public information: board, hand size, life)
        self.threat: dict[str, int] = {}
        self._next_fake = -1_000_000
        # Forge's effect objects ("Rhys the Exiled's Regeneration", "Intet, the Dreamer's Effect — May
        # Look", "The Monarch"): rules bookkeeping that Forge keeps in the command zone, not cards
        self._effects: set[int] = set()
        # Commanders start in the command zone with no event; they get their real id when they first move.
        self._waiting: dict[tuple[int, str], int] = {}
        for seat, names in enumerate(commanders[:seats]):
            for name in names:
                ref = self._fake({"name": name, "owner": seat, "commander": True})
                self._waiting[(seat, name)] = ref
                self.zones[seat]["cz"].append(ref)

    def _fake(self, card: dict[str, Any]) -> int:
        self._next_fake -= 1
        self.cards[self._next_fake] = card
        return self._next_fake

    def _remove(self, ref: int) -> None:
        if ref in self.stack:
            self.stack.remove(ref)
        for z in self.zones:
            for cards in z.values():
                if ref in cards:
                    cards.remove(ref)
                    return

    def _claim(self, c: dict[str, Any]) -> None:
        """A commander's first event: its stand-in in the command zone takes the card's real id."""
        seat = c.get("owner")
        name = str(c.get("card", ""))
        if c.get("commander") and isinstance(seat, int) and (seat, name) in self._waiting:
            ref = self._waiting.pop((seat, name))
            cid = int(c.get("id", 0))
            for z in self.zones[seat].values():
                if ref in z:
                    z[z.index(ref)] = cid

    def _know(self, c: dict[str, Any], public: bool) -> int:
        """The card's id, recording its name only when everyone can see it (or hands are shown)."""
        cid = int(c.get("id", 0))
        seat = c.get("owner")
        name = str(c.get("card", ""))
        self._claim(c)
        if public or self.hands:
            info = self.cards.setdefault(cid, {"name": name, "owner": seat})
            info["name"] = name
            if c.get("land"):
                info["kind"] = "land"
            if c.get("commander"):
                info["commander"] = True
        return cid

    def _place(self, ref: int, owner: Any, to: str) -> None:
        if to == "Stack":
            self.stack.append(ref)
            return
        if not isinstance(owner, int) or not 0 <= owner < len(self.zones):
            return
        key = {"Battlefield": "bf", "Graveyard": "gy", "Exile": "ex", "Command": "cz", "Hand": "hand"}.get(to)
        if key:
            self.zones[owner][key].append(ref)

    def _controller(self, ref: int) -> int | None:
        for i, z in enumerate(self.zones):
            if ref in z["bf"]:
                return i
        return None

    def take_control(self, ref: int, seat: Any) -> None:
        """Move a permanent to another seat's battlefield (a control change)."""
        if not isinstance(seat, int) or not 0 <= seat < len(self.zones):
            return
        was = self._controller(ref)
        if was is None or was == seat:
            return
        self.zones[was]["bf"].remove(ref)
        self.zones[seat]["bf"].append(ref)

    def eliminate(self, seat: int) -> None:
        """A player loses. Every card they own leaves the game, stolen ones too (CR 800.4a); Forge logs no
        moves for those. Cards they had taken from others go back or into exile, which it does log. When only
        two players are left the game is over and Forge leaves the final board as it was."""
        if len(self.zones) - len(self.out) > 2:
            gone = {ref for ref, c in self.cards.items() if c.get("owner") == seat}
            for z in self.zones:
                for cards in z.values():
                    cards[:] = [ref for ref in cards if ref not in gone]
            self.stack = [ref for ref in self.stack if ref not in gone]
            if 0 <= seat < len(self.zones):
                self.zones[seat]["hand"].clear()  # hidden cards have no recorded owner
        self.out.add(seat)

    def move(self, c: dict[str, Any], frm: str | None, to: str, seat: Any = None) -> None:
        """Move a card. ``seat`` is the zone's player from the event: on the battlefield, the controller."""
        name = str(c.get("card", ""))
        cid = int(c.get("id", 0))
        if cid in self._effects:
            return
        if is_effect(c, frm, to):
            self._effects.add(cid)
            return
        # claim first, so a commander cast from the command zone leaves it rather than showing in both
        self._claim(c)
        self._remove(cid)
        if self.cards.get(cid, {}).get("token") and to != "Battlefield":
            return  # a token that leaves the battlefield ceases to exist
        # a face-down stand-in for this card, from an earlier hidden move into exile
        self._remove(-cid)
        if to == "Battlefield" and frm is None:
            self._know(c, True)
            self.cards[cid]["token"] = True
        face_down = to == "Exile" and frm in ("Library", "Hand")
        if face_down:
            ref = -cid
            self.cards[ref] = {
                "name": name if self.hands else None,
                "owner": c.get("owner"),
                "face_down": True,
            }
            self._place(ref, c.get("owner"), to)
            return
        public = to in PUBLIC or to == "Stack"
        self._know(c, public)
        if to != "Battlefield":
            self.tapped.discard(cid)
            self.attacking.discard(cid)
            self.power.pop(cid, None)
            self.pt.pop(cid, None)
            self.counters.pop(cid, None)
        where = seat if to == "Battlefield" and isinstance(seat, int) else c.get("owner")
        self._place(cid, where, to)

    def apply(self, e: Event) -> None:
        kind = e.get("type")
        state = e.get("state") or {}
        if state.get("life"):
            self.life = list(state["life"])
        if "cmdr_damage" in state:
            self.cmdr = {k: v for k, v in (state["cmdr_damage"] or {}).items() if v}
        if kind == "draw":
            c = e.get("card") or {}
            self._remove(int(c.get("id", 0)))
            self._know(c, False)
            seat = e.get("seat")
            self._place(int(c.get("id", 0)), seat if isinstance(seat, int) else c.get("owner"), "Hand")
        elif kind == "zone_change":
            frm, to = e.get("from"), e.get("to")
            self.move(e.get("card") or {}, str(frm) if frm else None, str(to), e.get("seat"))
        elif kind == "control_change":
            self.take_control(int((e.get("card") or {}).get("id", 0)), e.get("seat"))
        elif kind == "card_stats":
            c = e.get("card") or {}
            cid = int(c.get("id", 0))
            if isinstance(e.get("power"), int) and isinstance(e.get("toughness"), int):
                self.power[cid] = e["power"]
                self.pt[cid] = f"{e['power']}/{e['toughness']}"
                if cid in self.cards:
                    self.cards[cid].setdefault("kind", "creature")
            else:  # no longer a creature
                self.power.pop(cid, None)
                self.pt.pop(cid, None)
            counters = {str(k): int(v) for k, v in (e.get("counters") or {}).items() if int(v) > 0}
            if counters:
                self.counters[cid] = counters
            else:
                self.counters.pop(cid, None)
        elif kind == "spell_cast":
            src = e.get("source") or {}
            text = str(e.get("text", ""))
            cid = self._know(src, True)  # a cast spell is shown to everyone
            if "Creature" in text:
                self.cards[cid]["kind"] = "creature"
            m = _PT.search(text)
            if m:
                self.cards[cid]["pt"] = f"{m.group(1)}/{m.group(2)}"
        elif kind in ("combat_snapshot", "end_step_snapshot"):
            self.tapped.clear()
            if kind == "end_step_snapshot":
                self.attacking.clear()
            for b in e.get("board") or []:
                for cr in b.get("creatures") or []:
                    cid = int(cr.get("id", 0))
                    # snapshots list creatures by controller; this also fixes logs from before the
                    # bridge logged control changes
                    self.take_control(cid, b.get("seat"))
                    if cid in self.cards:
                        self.cards[cid].setdefault("kind", "creature")
                    if isinstance(cr.get("power"), int):
                        self.power[cid] = cr["power"]
                        if isinstance(cr.get("toughness"), int):
                            self.pt[cid] = f"{cr['power']}/{cr['toughness']}"
                    if cr.get("tapped"):
                        self.tapped.add(cid)
        elif kind == "attack":
            for a in e.get("attackers") or []:
                cid = int((a.get("card") or {}).get("id", 0))
                self.attacking.add(cid)
                self.tapped.add(cid)
        elif kind == "turn_start":
            self.attacking.clear()
            self.tapped.clear()
            threats = e.get("threats")
            if isinstance(threats, dict):
                self.threat = {str(k): int(v) for k, v in threats.items()}
        elif kind == "life_change" and not state.get("life"):
            seat = e.get("seat")
            if isinstance(seat, int) and 0 <= seat < len(self.life):
                self.life[seat] = int(e.get("to", self.life[seat]))
        elif kind == "player_eliminated" and isinstance(e.get("seat"), int):
            self.eliminate(e["seat"])

    def frame(self) -> dict[str, Any]:
        on_board = {ref for z in self.zones for ref in z["bf"]}
        seats = []
        for i, z in enumerate(self.zones):
            seat: dict[str, Any] = {k: list(v) for k, v in z.items() if k != "hand"}
            seat["hand"] = list(z["hand"]) if self.hands else len(z["hand"])
            seat["out"] = i in self.out
            seats.append(seat)
        return {
            "life": list(self.life),
            "cmdr": dict(self.cmdr),
            "stack": list(self.stack),
            "seats": seats,
            "tapped": sorted(self.tapped & on_board),
            "attacking": sorted(self.attacking & on_board),
            "power": {str(k): v for k, v in self.power.items() if k in on_board},
            "pt": {str(k): v for k, v in self.pt.items() if k in on_board},
            "counters": {str(k): v for k, v in self.counters.items() if k in on_board},
            "threat": dict(self.threat),
        }


def _diff(prev: dict[str, Any], cur: dict[str, Any]) -> dict[str, Any]:
    """Only what changed since the previous step; ``seats`` maps the changed seats' numbers to their zones.
    The viewer rebuilds each full board by carrying the rest forward. Keeps a long game's replay small."""
    out = {k: v for k, v in cur.items() if k != "seats" and prev.get(k) != v}
    old = prev.get("seats") or []
    seats = {str(i): z for i, z in enumerate(cur["seats"]) if i >= len(old) or old[i] != z}
    if seats:
        out["seats"] = seats
    return out


def full_boards(steps: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The full board at each step, from ``replay``'s diffs (what the viewer does, for tests)."""
    boards: list[dict[str, Any]] = []
    cur: dict[str, Any] = {"seats": []}
    for s in steps:
        d = s["board"]
        seats = list(cur["seats"])
        for i, z in (d.get("seats") or {}).items():
            while len(seats) <= int(i):
                seats.append({})
            seats[int(i)] = z
        cur = {**cur, **{k: v for k, v in d.items() if k != "seats"}, "seats": seats}
        boards.append(cur)
    return boards


def _start(events: Sequence[Event], at: int) -> int:
    """Where a line's events begin. Forge may log a card's zone change just before the event a line
    describes (the land's move, then ``land_played``); those belong to the line, not the one before it."""
    if not 0 <= at < len(events):
        return at
    e = events[at]
    c = e.get("card") if e.get("type") == "land_played" else e.get("source")
    cid = c.get("id") if isinstance(c, dict) else None
    i = at
    while cid is not None and i > 0:
        prev = events[i - 1]
        if prev.get("type") != "zone_change" or (prev.get("card") or {}).get("id") != cid:
            break
        i -= 1
    return i


def replay(
    events: Sequence[Event],
    names: list[str],
    commanders: Sequence[Sequence[str]],
    hands: bool = False,
    complete: bool = True,
) -> dict[str, Any]:
    """Every public log line of the game, each with the board after it. ``commanders[seat]`` names the
    commanders in each seat, which start in the command zone without an event.

    For a game still being played, pass ``complete=False``: the last lines can still change (a draw count
    grows, a board takes in the events that follow), so they're left out until more events arrive. Every
    step returned is then final, so a spectator can append new steps to the ones it already has."""
    log = build_log(events, names)
    lines = [(t, ln) for t, turn in enumerate(log["turns"]) for ln in turn["lines"]]
    lines.sort(key=lambda x: x[1]["at"])  # already in order; sort is stable and keeps it so
    board = _Board(len(names), commanders, hands)
    # A line's board is the one just before the next line's events begin, so it takes in the quiet events
    # that follow it (Forge logs some moves after the event a line describes, and some just before it).
    starts = [_start(events, ln["at"]) for _, ln in lines]
    ends = []
    for k, (_, ln) in enumerate(lines):
        later = next((a for a in starts[k + 1 :] if a > starts[k]), len(events))
        ends.append(max(later, ln["at"] + 1))
    steps: list[dict[str, Any]] = []
    k = 0
    for i, e in enumerate(events):
        board.apply(e)
        while k < len(lines) and ends[k] <= i + 1:
            t, ln = lines[k]
            steps.append({"turn": t, "seat": ln["seat"], "text": ln["text"], "board": board.frame()})
            k += 1
    if complete:
        for t, ln in lines[k:]:
            steps.append({"turn": t, "seat": ln["seat"], "text": ln["text"], "board": board.frame()})
    else:
        steps = [s for s, end in zip(steps, ends, strict=False) if end < len(events)]
    used: set[int] = set()
    for s in steps:
        b = s["board"]
        assert isinstance(b, dict)
        used.update(b["stack"])
        for z in b["seats"]:
            for key in ("bf", "gy", "ex", "cz"):
                used.update(z[key])
            if isinstance(z["hand"], list):
                used.update(z["hand"])
    cards = {str(ref): board.cards[ref] for ref in sorted(used) if ref in board.cards}
    turns = [{k: t[k] for k in ("kind", "round", "active")} for t in log["turns"]]
    prev: dict[str, Any] = {}
    for s in steps:
        full = s["board"]
        s["board"] = _diff(prev, full)
        prev = full
    return {
        "winner_seat": log["winner_seat"],
        "end_reason": log["end_reason"],
        "turns": turns,
        "cards": cards,
        "steps": steps,
    }
