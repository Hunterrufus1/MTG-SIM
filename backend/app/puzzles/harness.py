"""Board-state puzzles for the AI.

A puzzle (``data/puzzles/*.yaml``) sets up a board with Forge's GameState keys, lets the AI play the
given number of turns, and passes when the final state meets any one accepted answer:

    id: lethal-01
    category: lethal            # lethal | must_answer | hold_up | threat | block
    description: Swing with everything for exactly lethal.
    players: 2
    seat: 0                     # the seat being tested
    turns: 0                    # extra turns to play after the current one (0 = this turn only)
    state: |
      activeplayer=p0
      activephase=MAIN1
      p0life=20
      p0battlefield=Grizzly Bears;Hill Giant
      p1life=5
    rules:                      # optional bridge rule overrides, e.g. an AI setting that is off by default
      ai_spell_timing: true
    accept:
      - eliminated: [1]         # these seats lost
      - win: true               # the tested seat won
      - survives: true          # the tested seat is still in the game
      - life_at_most: {seat: 1, life: 0}
      - life_at_least: {seat: 0, life: 25}
      - in_zone: {seat: 1, zone: graveyard, card: Phyrexian Arena}
      - not_in_zone: {seat: 1, zone: battlefield, card: Phyrexian Arena}
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.engine.bridge import Bridge, BridgeError

CATEGORIES = ("lethal", "must_answer", "hold_up", "threat", "block")
_CHECKS = {"eliminated", "win", "survives", "life_at_most", "life_at_least", "in_zone", "not_in_zone"}


class PuzzleError(ValueError):
    pass


@dataclass(frozen=True)
class Puzzle:
    id: str
    category: str
    description: str
    players: int
    seat: int
    turns: int
    state: list[str]
    accept: list[dict[str, Any]]
    seed: int = 1
    path: Path | None = field(default=None, compare=False)
    rules: dict[str, Any] = field(default_factory=dict)

    def to_bridge(self) -> dict[str, Any]:
        req: dict[str, Any] = {
            "puzzle_id": self.id,
            "players": self.players,
            "state": self.state,
            "turns": self.turns,
            "seed": self.seed,
        }
        if self.rules:
            req["rules"] = dict(self.rules)
        return req


@dataclass(frozen=True)
class Outcome:
    passed: bool
    detail: str
    result: dict[str, Any] | None = None


def parse_puzzle(data: dict[str, Any], path: Path | None = None) -> Puzzle:
    where = str(path) if path else data.get("id", "puzzle")
    for key in ("id", "category", "state", "accept"):
        if key not in data:
            raise PuzzleError(f"{where}: missing '{key}'")
    if data["category"] not in CATEGORIES:
        raise PuzzleError(f"{where}: category must be one of {CATEGORIES}")
    players = int(data.get("players", 2))
    if players not in (2, 3, 4):
        raise PuzzleError(f"{where}: players must be 2 to 4")
    state = [
        ln.strip() for ln in str(data["state"]).splitlines() if ln.strip() and not ln.strip().startswith("#")
    ]
    accept = data["accept"]
    if not isinstance(accept, list) or not accept:
        raise PuzzleError(f"{where}: 'accept' must be a non-empty list")
    for a in accept:
        if not isinstance(a, dict) or len(a) != 1 or next(iter(a)) not in _CHECKS:
            raise PuzzleError(f"{where}: each accepted answer is one of {sorted(_CHECKS)}, got {a!r}")
    seat = int(data.get("seat", 0))
    if not 0 <= seat < players:
        raise PuzzleError(f"{where}: seat out of range")
    rules = data.get("rules", {})
    if not isinstance(rules, dict) or not all(isinstance(k, str) and k.startswith("ai_") for k in rules):
        raise PuzzleError(f"{where}: 'rules' must map AI rule names (ai_...) to values")
    return Puzzle(
        id=str(data["id"]),
        category=str(data["category"]),
        description=str(data.get("description", "")),
        players=players,
        seat=seat,
        turns=int(data.get("turns", 0)),
        state=state,
        accept=accept,
        seed=int(data.get("seed", 1)),
        path=path,
        rules=rules,
    )


def load_puzzles(folder: Path) -> list[Puzzle]:
    puzzles = []
    for p in sorted(folder.glob("*.yaml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        puzzles.append(parse_puzzle(data, p))
    ids = [p.id for p in puzzles]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise PuzzleError(f"duplicate puzzle ids: {sorted(dupes)}")
    return puzzles


def _check(check: dict[str, Any], pz: Puzzle, result: dict[str, Any]) -> bool:
    ((kind, arg),) = check.items()
    players = {p["seat"]: p for p in result["players"]}
    me = players[pz.seat]
    if kind == "eliminated":
        return all(bool(players[int(s)]["lost"]) for s in arg)
    if kind == "win":
        return bool(me["won"]) == bool(arg)
    if kind == "survives":
        return (not me["lost"]) == bool(arg)
    if kind == "life_at_most":
        p = players[int(arg["seat"])]
        return bool(p["lost"]) or int(p["life"]) <= int(arg["life"])
    if kind == "life_at_least":
        p = players[int(arg["seat"])]
        return not p["lost"] and int(p["life"]) >= int(arg["life"])
    if kind in ("in_zone", "not_in_zone"):
        zone = players[int(arg["seat"])]["zones"].get(str(arg["zone"]).lower(), [])
        present = str(arg["card"]) in zone
        return present if kind == "in_zone" else not present
    raise PuzzleError(f"unknown check {kind}")


def evaluate(pz: Puzzle, result: dict[str, Any]) -> Outcome:
    for check in pz.accept:
        if _check(check, pz, result):
            return Outcome(True, f"met {check}", result)
    summary = ", ".join(
        f"p{p['seat']} {'out' if p['lost'] else str(p['life']) + ' life'}" for p in result["players"]
    )
    return Outcome(False, f"no accepted answer met ({summary}; ended: {result['end_reason']})", result)


def run_puzzle(bridge: Bridge, pz: Puzzle) -> Outcome:
    try:
        result = bridge.run_puzzle(pz.to_bridge())
    except BridgeError as e:
        return Outcome(False, f"engine error: {e}")
    return evaluate(pz, result)
