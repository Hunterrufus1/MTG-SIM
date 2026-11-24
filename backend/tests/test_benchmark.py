import json
from collections import Counter
from pathlib import Path

from test_batch import FakePool, decks

from app.runs.batch import AI_VERSION, ai_version, run_batch
from app.runs.benchmark import POD, compare, deck_plans, pod_paths, summarize
from app.runs.rules import preset
from app.stats.blunders import GameBlunders


def test_deck_plans_reads_events_before_first_turn() -> None:
    events = [
        {"type": "game_start"},
        {"type": "deck_plan", "seat": 0, "archetype": "ramp", "strategies": ["tokens"], "combos": []},
        {"type": "deck_plan", "seat": 1, "archetype": "aggro", "strategies": [], "combos": ["x"]},
        {"type": "turn_start", "seat": 0, "turn": 1},
        {"type": "deck_plan", "seat": 2, "archetype": "combo"},  # never logged mid-game; ignored
    ]
    plans = deck_plans(events)
    assert plans == {
        0: {"archetype": "ramp", "strategies": ["tokens"], "combos": [], "forced": False},
        1: {"archetype": "aggro", "strategies": [], "combos": ["x"], "forced": False},
    }


def _blunders(turns: dict[int, int], counts: dict[int, dict[str, int]]) -> GameBlunders:
    gb = GameBlunders()
    gb.turns_by_seat.update(turns)
    for seat, c in counts.items():
        gb.by_seat[seat] = Counter(c)
    return gb


def test_summarize_maps_seats_to_decks_and_archetypes() -> None:
    plans = {0: {"archetype": "ramp", "strategies": ["tokens"]}, 1: {"archetype": "aggro", "strategies": []}}
    games = [
        {
            "seat_order": [0, 1],
            "result": {"winner_slot": 0, "duration_ms": 30000},
            "blunders": _blunders({0: 10, 1: 10}, {0: {"unused_mana": 2}, 1: {"bad_attack": 1}}),
            "plans": plans,
        },
        {
            # seats swapped: seat 0 plays deck slot 1 (aggro), seat 1 plays slot 0 (ramp)
            "seat_order": [1, 0],
            "result": {"winner_slot": None, "duration_ms": 50000},
            "blunders": _blunders({0: 10, 1: 10}, {0: {"missed_lethal": 1}, 1: {"unused_mana": 1}}),
            "plans": {0: plans[1], 1: plans[0]},
        },
    ]
    s = summarize(["A", "B"], games, "v1", 7, False)
    a, b = s["decks"]
    assert a["deck"] == "A" and a["archetype"] == "ramp" and a["strategies"] == ["tokens"]
    assert a["turns"] == 20 and a["counts"]["unused_mana"] == 3 and a["total_per_100_turns"] == 15.0
    assert b["archetype"] == "aggro" and b["counts"] == {
        "missed_lethal": 1,
        "unused_mana": 0,
        "bad_attack": 1,
    }
    assert a["win_rate"] == 0.5 and b["win_rate"] == 0.0 and s["draws"] == 1
    assert s["archetypes"]["ramp"]["total_per_100_turns"] == 15.0
    assert s["archetypes"]["aggro"]["total_per_100_turns"] == 10.0
    assert s["overall"]["turns"] == 40 and s["overall"]["total_per_100_turns"] == 12.5
    assert s["seconds_per_game"] == {"mean": 40.0, "median": 40.0, "max": 50.0}

    better = json.loads(json.dumps(s))
    better["ai_version"] = "v2"
    better["overall"]["total_per_100_turns"] = 10.0
    lines = compare(s, better)
    assert lines[0] == "v1 -> v2"
    assert "12.50 -> 10.00 (-2.50)" in lines[1]


def test_summarize_with_no_games() -> None:
    s = summarize(["A"], [], "v1", 1, False)
    assert s["games"] == 0 and s["overall"]["total_per_100_turns"] is None
    assert s["seconds_per_game"]["mean"] is None and s["decks"][0]["archetype"] == "unknown"


def test_flat_mc_reaches_the_bridge_and_marks_the_version(tmp_path: Path) -> None:
    pool = FakePool()
    run_batch(pool, decks(4), preset("standard", "4p"), 2, 1, tmp_path, ai_flat_mc=True)  # type: ignore[arg-type]
    assert all(r["rules"]["ai_flat_mc"] is True for r in pool.requests)
    assert json.loads((tmp_path / "run.json").read_text())["ai_version"] == AI_VERSION + "+mc"
    assert ai_version() == AI_VERSION

    off = FakePool()
    run_batch(off, decks(4), preset("standard", "4p"), 1, 1, tmp_path / "off")  # type: ignore[arg-type]
    assert off.requests[0]["rules"]["ai_flat_mc"] is False


def test_pod_files_exist() -> None:
    paths = pod_paths(Path(__file__).resolve().parents[2] / "data" / "decks")
    assert [p.stem for p in paths] == list(POD) and all(p.is_file() for p in paths)
