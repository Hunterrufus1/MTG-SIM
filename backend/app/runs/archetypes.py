"""The archetype benchmark: does the AI play every kind of deck about as well?

``mtgsim benchmark --archetypes`` plays a 1v1 round robin of nine decks of different archetypes (the four
sample precons plus storm, blink, reanimator and control decks), the same seeds every time, and writes
each deck's win rate and how the AI played it. Judge an AI change by whether the spread of win rates
shrinks and the play numbers of the weak decks improve, not only by blunders.

Play numbers, per deck, from the event logs (each counted on the deck's own turns):

- ``spells_per_turn``: spells cast (storm copies are not cast and don't count).
- ``unused_lands``: untapped lands at the end step.
- ``castable_held``: sorcery-speed spells left in hand whose mana value fits those untapped lands (colours
  and X ignored, so a rough count).
- ``storm_cards``, ``storm_first``, ``spells_before_storm``: spells with storm the deck cast, how many came
  first in the turn (so no copies), and the average number of spells cast that turn before one.
- ``noncombat_wins``: wins where the last life the opponent lost was not combat damage, or that weren't by
  life at all (storm, drain, alternate wins).

Why 1v1: a round robin of pairs gives every deck the same opponents, which a four-player pod of nine
decks can't. Commander is mostly played four-handed, so check a change in the four-player benchmark too.
"""

from __future__ import annotations

import gzip
import json
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Any

from app.stats.core import wilson

# deck file (in data/decks) -> archetype label
DECKS: dict[str, str] = {
    "elves": "tribal, go wide",
    "dragons": "tribal, big creatures",
    "wizards": "spells, tribal",
    "deathtoll": "aristocrats",
    "storm-codie": "storm (rituals and wheels)",
    "storm-ral": "storm (cantrips and engines)",
    "blink": "blink",
    "reanimator": "reanimator",
    "control": "control, alternate wins",
}
SEED = 20261216
GAMES_PER_PAIR = 6
Event = dict[str, Any]


def deck_paths(decks_dir: Path) -> list[Path]:
    return [decks_dir / f"{name}.txt" for name in DECKS]


def pairs(n: int) -> list[tuple[int, int]]:
    """Every pair of deck indices once, in a fixed order."""
    return list(combinations(range(n), 2))


def pair_seed(seed: int, i: int, j: int) -> int:
    return seed + 100 * i + j


@dataclass
class SeatPlay:
    """How one seat played one game."""

    turns: int = 0
    spells: int = 0
    unused_lands: int = 0
    castable_held: int = 0
    storm_before: list[int] = field(default_factory=list)  # spells cast before each storm card that turn

    def add(self, other: SeatPlay) -> None:
        self.turns += other.turns
        self.spells += other.spells
        self.unused_lands += other.unused_lands
        self.castable_held += other.castable_held
        self.storm_before.extend(other.storm_before)


def play_stats(events: Iterable[Event]) -> dict[int, SeatPlay]:
    """Seat -> how it played, from one game's events."""
    out: dict[int, SeatPlay] = {}
    stacked: set[int] = set()  # cards that went to the stack: a spell cast with another id is a copy
    cast_this_turn = 0
    last: tuple[int, int, int] | None = None  # (seat, card id, spells before it) of the latest cast

    def seat(s: int) -> SeatPlay:
        return out.setdefault(s, SeatPlay())

    for ev in events:
        kind = ev.get("type")
        if kind == "turn_start":
            cast_this_turn = 0
            last = None
            seat(int(ev["seat"])).turns += 1
        elif kind == "zone_change" and ev.get("to") == "Stack":
            stacked.add(int(ev.get("card", {}).get("id", -1)))
        elif kind == "spell_cast":
            cid = int(ev.get("source", {}).get("id", -1))
            if cid not in stacked:
                continue  # a copy (storm, Twinning): not cast, doesn't add to the storm count
            s = int(ev["seat"])
            if ev.get("active") == s:
                seat(s).spells += 1
            last = (s, cid, cast_this_turn)
            cast_this_turn += 1
        elif kind == "ability_activated" and last is not None:
            text = str(ev.get("text", ""))
            if int(ev.get("source", {}).get("id", -2)) == last[1] and text.startswith("Storm"):
                seat(last[0]).storm_before.append(last[2])
                last = None
        elif kind == "end_step_snapshot":
            active = ev.get("active")
            for b in ev.get("board", []):
                if b.get("seat") != active:
                    continue
                lands = int(b.get("untapped_lands", 0))
                sp = seat(int(active))
                sp.unused_lands += lands
                sp.castable_held += sum(
                    1
                    for h in b.get("hand", [])
                    if not h.get("land") and not h.get("instant_speed") and h.get("cmc", 99) <= lands
                )
    return out


def read_events(path: Path) -> list[Event]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def noncombat_win(result: dict[str, Any]) -> bool:
    """The winner's last opponent lost to something other than combat damage."""
    losers = [p for p in result.get("players", []) if not p.get("won")]
    last = max(losers, key=lambda p: p.get("elimination_order", 0), default=None)
    if last is None:
        return False
    return last.get("elimination_cause") != "LifeReachedZero" or not last.get("last_loss_combat", True)


def summarize(
    names: Sequence[str],
    labels: Sequence[str],
    games: Iterable[dict[str, Any]],
    ai_version: str,
    seed: int,
    games_per_pair: int,
) -> dict[str, Any]:
    """Each game is {"decks": (i, j) deck indices by slot, "result": ..., "play": {seat: SeatPlay}}."""
    n = len(names)
    played = [0] * n
    wins = [0] * n
    noncombat = [0] * n
    play = [SeatPlay() for _ in range(n)]
    head: dict[tuple[int, int], list[int]] = {}
    draws = 0
    durations: list[float] = []
    total = 0
    for g in games:
        total += 1
        res = g["result"]
        slots: Sequence[int] = g["decks"]
        durations.append(res.get("duration_ms", 0) / 1000)
        for d in slots:
            played[d] += 1
        for p in res.get("players", []):
            sp = g["play"].get(int(p["seat"]))
            if sp is not None:
                play[slots[int(p["slot"])]].add(sp)
        key = (min(slots), max(slots))
        h = head.setdefault(key, [0, 0])
        winner = res.get("winner_slot")
        if winner is None:
            draws += 1
            continue
        w = slots[int(winner)]
        wins[w] += 1
        h[0 if w == key[0] else 1] += 1
        if noncombat_win(res):
            noncombat[w] += 1
    decks: list[dict[str, Any]] = []
    for d in range(n):
        r = wilson(wins[d], played[d])
        p = play[d]
        t = p.turns or 1
        sb = p.storm_before
        decks.append(
            {
                "deck": names[d],
                "archetype": labels[d],
                "games": played[d],
                "wins": wins[d],
                "win_rate": round(r.rate, 4),
                "low": round(r.low, 4),
                "high": round(r.high, 4),
                "noncombat_wins": noncombat[d],
                "turns": p.turns,
                "spells_per_turn": round(p.spells / t, 2),
                "unused_lands": round(p.unused_lands / t, 2),
                "castable_held": round(p.castable_held / t, 2),
                "storm_cards": len(sb),
                "storm_first": sum(1 for x in sb if x == 0),
                "spells_before_storm": round(statistics.fmean(sb), 2) if sb else None,
            }
        )
    rates = [d["win_rate"] for d in decks if d["games"]]
    return {
        "ai_version": ai_version,
        "seed": seed,
        "games_per_pair": games_per_pair,
        "games": total,
        "draws": draws,
        "spread": {
            "max_minus_min": round(max(rates) - min(rates), 4) if rates else None,
            "stdev": round(statistics.pstdev(rates), 4) if rates else None,
        },
        "seconds_per_game": round(statistics.fmean(durations), 1) if durations else None,
        "decks": sorted(decks, key=lambda d: -d["win_rate"]),
        "head_to_head": [{"decks": [names[i], names[j]], "wins": hw} for (i, j), hw in sorted(head.items())],
    }


def lines(summary: dict[str, Any]) -> list[str]:
    """A readable table of the summary."""
    out = [
        f"{'Deck':<12} {'Archetype':<30} {'Win rate (95%)':<20} {'Not combat':>10}"
        f" {'Spells/turn':>11} {'Unused lands':>12} {'Held':>5} {'Storm first':>12}"
    ]
    for d in summary["decks"]:
        storm = f"{d['storm_first']}/{d['storm_cards']}" if d["storm_cards"] else "-"
        out.append(
            f"{d['deck']:<12} {d['archetype']:<30} "
            f"{d['win_rate']:.2f} ({d['low']:.2f}-{d['high']:.2f}){'':<5} {d['noncombat_wins']:>10}"
            f" {d['spells_per_turn']:>11} {d['unused_lands']:>12} {d['castable_held']:>5} {storm:>12}"
        )
    s = summary["spread"]
    out.append(f"Spread of win rates: {s['max_minus_min']} (highest minus lowest), stdev {s['stdev']}")
    return out


def compare(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Readable lines: the spread and each deck's win rate and play numbers, old -> new."""
    out = [
        f"{old['ai_version']} -> {new['ai_version']}",
        "spread (highest minus lowest): "
        f"{old['spread']['max_minus_min']} -> {new['spread']['max_minus_min']}",
        f"spread (stdev): {old['spread']['stdev']} -> {new['spread']['stdev']}",
    ]
    before = {d["deck"]: d for d in old["decks"]}
    for d in new["decks"]:
        o = before.get(d["deck"])
        if o is None:
            continue
        out.append(
            f"{d['deck']}: win {o['win_rate']} -> {d['win_rate']}, spells/turn {o['spells_per_turn']} -> "
            f"{d['spells_per_turn']}, held {o['castable_held']} -> {d['castable_held']}, "
            f"not combat {o['noncombat_wins']} -> {d['noncombat_wins']}"
        )
    return out
