"""The fixed AI benchmark: the same pod, seeds and rules every time, so AI versions can be compared.

``mtgsim benchmark`` plays it and writes a summary: blunders per 100 turns for each deck and each
Forge archetype (read from the ``deck_plan`` events the bridge logs at game start), win rates and
seconds per game. ``--compare`` prints the change against an earlier summary.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from app.stats.blunders import KINDS, GameBlunders
from app.stats.core import wilson

POD = ("elves", "dragons", "wizards", "deathtoll")
SEED = 20261124
GAMES = 200
Event = dict[str, Any]


def pod_paths(decks_dir: Path) -> list[Path]:
    return [decks_dir / f"{name}.txt" for name in POD]


def deck_plans(events: Iterable[Event]) -> dict[int, dict[str, Any]]:
    """Seat -> what Forge's AI made of that deck (archetype, commander strategies, known combos)."""
    plans: dict[int, dict[str, Any]] = {}
    for ev in events:
        if ev.get("type") == "deck_plan":
            plans[int(ev["seat"])] = {
                "archetype": ev.get("archetype", "unknown"),
                "strategies": list(ev.get("strategies", [])),
                "combos": list(ev.get("combos", [])),
                "forced": bool(ev.get("forced", False)),
            }
        elif ev.get("type") == "turn_start":
            break  # all plans come right after game_start
    return plans


def _rates(counts: Counter[str], turns: int) -> dict[str, Any]:
    total = sum(counts[k] for k in KINDS)
    return {
        "turns": turns,
        "counts": {k: counts[k] for k in KINDS},
        "per_100_turns": {k: round(100 * counts[k] / turns, 2) if turns else None for k in KINDS},
        "total_per_100_turns": round(100 * total / turns, 2) if turns else None,
    }


def summarize(
    deck_names: Sequence[str],
    games: Sequence[dict[str, Any]],
    ai_version: str,
    seed: int,
    flat_mc: bool,
) -> dict[str, Any]:
    """Each game is {"seat_order", "result", "blunders": GameBlunders, "plans": deck_plans(...)}."""
    slots = len(deck_names)
    turns = [0] * slots
    counts = [Counter[str]() for _ in range(slots)]
    wins = [0] * slots
    mulls = [0] * slots
    seen = [0] * slots
    # one-seat look-ahead runs: games and wins of each deck with the look-ahead and without it
    mc_games = [0] * slots
    mc_wins = [0] * slots
    plain_games = [0] * slots
    plain_wins = [0] * slots
    archetypes: list[Counter[str]] = [Counter() for _ in range(slots)]
    strategies: list[Counter[str]] = [Counter() for _ in range(slots)]
    arch_turns: Counter[str] = Counter()
    arch_counts: dict[str, Counter[str]] = {}
    durations: list[float] = []
    draws = 0
    for g in games:
        gb: GameBlunders = g["blunders"]
        res = g["result"]
        durations.append(res.get("duration_ms", 0) / 1000)
        if res.get("winner_slot") is None:
            draws += 1
        else:
            wins[int(res["winner_slot"])] += 1
        looked = {int(p["slot"]) for p in res.get("players", []) if p.get("look_ahead")}
        for p in res.get("players", []):
            if "mulligans" in p:
                seen[int(p["slot"])] += 1
                mulls[int(p["slot"])] += int(p["mulligans"])
        for slot in g["seat_order"]:
            won = res.get("winner_slot") == slot
            if slot in looked:
                mc_games[slot] += 1
                mc_wins[slot] += won
            else:
                plain_games[slot] += 1
                plain_wins[slot] += won
        for seat, slot in enumerate(g["seat_order"]):
            t = gb.turns_by_seat.get(seat, 0)
            c = gb.by_seat.get(seat, Counter())
            turns[slot] += t
            counts[slot].update(c)
            plan = g["plans"].get(seat, {})
            arch = plan.get("archetype", "unknown")
            archetypes[slot][arch] += 1
            strategies[slot].update(plan.get("strategies", []))
            arch_turns[arch] += t
            arch_counts.setdefault(arch, Counter()).update(c)
    n = len(games)
    decks = []
    for s, name in enumerate(deck_names):
        decks.append(
            {
                "deck": name,
                "archetype": archetypes[s].most_common(1)[0][0] if archetypes[s] else "unknown",
                "strategies": sorted(k for k, v in strategies[s].items() if n and v >= n / 2),
                "win_rate": round(wins[s] / n, 4) if n else None,
                "mulligans_per_game": round(mulls[s] / seen[s], 2) if seen[s] else None,
                **_rates(counts[s], turns[s]),
            }
        )
        if mc_games[s] and plain_games[s]:
            decks[-1]["look_ahead"] = _win(mc_wins[s], mc_games[s])
            decks[-1]["without_look_ahead"] = _win(plain_wins[s], plain_games[s])
    total = Counter[str]()
    for c in counts:
        total.update(c)
    return {
        "ai_version": ai_version,
        "flat_mc": flat_mc,
        "seed": seed,
        "games": n,
        "draws": draws,
        "seconds_per_game": {
            "mean": round(statistics.fmean(durations), 1) if durations else None,
            "median": round(statistics.median(durations), 1) if durations else None,
            "max": round(max(durations), 1) if durations else None,
        },
        "overall": _rates(total, sum(turns)),
        "decks": decks,
        "archetypes": {a: _rates(arch_counts[a], arch_turns[a]) for a in sorted(arch_turns)},
    }


def _win(wins: int, games: int) -> dict[str, Any]:
    r = wilson(wins, games)
    return {
        "games": games,
        "wins": wins,
        "win_rate": round(r.rate, 4),
        "low": round(r.low, 4),
        "high": round(r.high, 4),
    }


def look_ahead_lines(summary: dict[str, Any]) -> list[str]:
    """Readable lines for a one-seat look-ahead run: each deck's win rate with and without it."""
    lines = []
    for d in summary["decks"]:
        if "look_ahead" not in d:
            continue
        a, b = d["look_ahead"], d["without_look_ahead"]
        lines.append(
            f"  {d['deck']:<10} with {a['win_rate']:.3f} ({a['low']:.2f}-{a['high']:.2f}, {a['games']} games)"
            f"  without {b['win_rate']:.3f} ({b['low']:.2f}-{b['high']:.2f}, {b['games']} games)"
        )
    if lines:
        mc = sum(d["look_ahead"]["wins"] for d in summary["decks"] if "look_ahead" in d)
        mg = sum(d["look_ahead"]["games"] for d in summary["decks"] if "look_ahead" in d)
        pw = sum(d["without_look_ahead"]["wins"] for d in summary["decks"] if "look_ahead" in d)
        pg = sum(d["without_look_ahead"]["games"] for d in summary["decks"] if "look_ahead" in d)
        a, b = _win(mc, mg), _win(pw, pg)
        lines.insert(
            0,
            f"Win rate with look-ahead {a['win_rate']:.3f} ({a['low']:.2f}-{a['high']:.2f})"
            f", without {b['win_rate']:.3f} ({b['low']:.2f}-{b['high']:.2f})",
        )
    return lines


def compare(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Readable lines: blunders per 100 turns and time per game, old -> new."""

    def fmt(a: float | None, b: float | None) -> str:
        if a is None or b is None:
            return f"{a} -> {b}"
        return f"{a:.2f} -> {b:.2f} ({b - a:+.2f})"

    lines = [
        f"{old['ai_version']} -> {new['ai_version']}",
        "overall blunders/100 turns: "
        + fmt(old["overall"]["total_per_100_turns"], new["overall"]["total_per_100_turns"]),
    ]
    for k in KINDS:
        lines.append(f"  {k}: " + fmt(old["overall"]["per_100_turns"][k], new["overall"]["per_100_turns"][k]))
    old_decks = {d["deck"]: d for d in old["decks"]}
    for d in new["decks"]:
        o = old_decks.get(d["deck"])
        if o is not None:
            lines.append(
                f"{d['deck']} ({d['archetype']}): "
                + fmt(o["total_per_100_turns"], d["total_per_100_turns"])
                + f", win rate {o['win_rate']} -> {d['win_rate']}"
                + (
                    f", mulligans {o['mulligans_per_game']} -> {d['mulligans_per_game']}"
                    if o.get("mulligans_per_game") is not None and d.get("mulligans_per_game") is not None
                    else ""
                )
            )
    for a, r in new["archetypes"].items():
        o = old["archetypes"].get(a)
        if o is not None:
            lines.append(f"archetype {a}: " + fmt(o["total_per_100_turns"], r["total_per_100_turns"]))
    lines.append(
        "seconds per game (mean): " + fmt(old["seconds_per_game"]["mean"], new["seconds_per_game"]["mean"])
    )
    return lines
