from collections import Counter

import pytest

from app.runs.rules import custom, preset
from app.runs.seats import game_seed, seat_orders


def test_four_player_rotation_is_balanced() -> None:
    plan = seat_orders(4, 8)
    assert plan.balanced and plan.note is None
    for seat in range(4):
        assert Counter(o[seat] for o in plan.orders) == {0: 2, 1: 2, 2: 2, 3: 2}
    # every ordered pair of neighbours appears equally often
    pairs = Counter((o[i], o[(i + 1) % 4]) for o in plan.orders[:4] for i in range(3))
    assert set(pairs.values()) == {1}


def test_uneven_split_is_reported() -> None:
    plan = seat_orders(4, 10)
    assert not plan.balanced
    assert plan.note is not None and "10 games" in plan.note
    first = Counter(o[0] for o in plan.orders)
    assert sorted(first.values()) == [2, 2, 3, 3]


def test_two_player_rotation() -> None:
    assert seat_orders(2, 3).orders == [[0, 1], [1, 0], [0, 1]]


def test_bad_inputs() -> None:
    with pytest.raises(ValueError):
        seat_orders(3, 10)
    with pytest.raises(ValueError):
        seat_orders(4, 0)


def test_game_seed_is_stable_and_distinct() -> None:
    seeds = [game_seed(42, i) for i in range(1000)]
    assert len(set(seeds)) == 1000
    assert seeds[0] == game_seed(42, 0)
    assert all(-(2**63) <= s < 2**63 for s in seeds)


def test_presets() -> None:
    four = preset("standard", "4p")
    assert (four.starting_life, four.commander_damage, four.first_mulligan_free, four.turn_cap) == (
        40,
        21,
        True,
        25,
    )
    duel = preset("standard", "1v1")
    assert duel.first_mulligan_free is False
    dc = preset("duel", "1v1")
    assert dc.starting_life == 20 and dc.banned_list == "duel"


def test_custom_rules() -> None:
    r = custom(preset("standard", "4p"), commander_damage=0, starting_life=30)
    assert r.preset == "custom" and r.to_bridge()["commander_damage"] == 0
    with pytest.raises(ValueError):
        custom(preset("standard", "4p"), turn_cap=1)
    with pytest.raises(ValueError):
        custom(preset("standard", "4p"), nonsense=1)
