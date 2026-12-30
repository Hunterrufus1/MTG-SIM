from pathlib import Path

import pytest

from app.puzzles.harness import CATEGORIES, PuzzleError, evaluate, load_puzzles, parse_puzzle

DATA = Path(__file__).resolve().parents[2] / "data" / "puzzles"


def test_suite_loads() -> None:
    puzzles = load_puzzles(DATA)
    assert len(puzzles) >= 10
    assert {p.category for p in puzzles} == set(CATEGORIES)
    for p in puzzles:
        assert any(line.startswith("activeplayer=") for line in p.state), p.id


def base() -> dict:
    return {
        "id": "t",
        "category": "lethal",
        "players": 2,
        "state": "activeplayer=p0\np1life=3",
        "accept": [{"eliminated": [1]}],
    }


def test_bad_puzzles_are_rejected() -> None:
    for broken in (
        {"category": "nope"},
        {"accept": []},
        {"accept": [{"wins": True}]},
        {"seat": 5},
        {"rules": {"turn_cap": 3}},
        {"rules": ["ai_spell_timing"]},
    ):
        with pytest.raises(PuzzleError):
            parse_puzzle({**base(), **broken})


def result(p0: dict, p1: dict) -> dict:
    empty = {"battlefield": [], "graveyard": [], "hand": [], "exile": [], "library": [], "command": []}
    return {
        "end_reason": "game_over",
        "players": [
            {"seat": 0, "life": 20, "lost": False, "won": False, "zones": empty, **p0},
            {"seat": 1, "life": 20, "lost": False, "won": False, "zones": empty, **p1},
        ],
    }


def test_evaluate_checks() -> None:
    pz = parse_puzzle(base())
    assert evaluate(pz, result({"won": True}, {"lost": True})).passed
    assert not evaluate(pz, result({}, {"life": 1})).passed
    pz2 = parse_puzzle(
        {
            **base(),
            "accept": [
                {"life_at_most": {"seat": 1, "life": 2}},
                {"in_zone": {"seat": 1, "zone": "graveyard", "card": "X"}},
            ],
        }
    )
    assert evaluate(pz2, result({}, {"life": 2})).passed
    zones = {"battlefield": [], "graveyard": ["X"], "hand": [], "exile": [], "library": [], "command": []}
    assert evaluate(pz2, result({}, {"zones": zones})).passed
    high = parse_puzzle({**base(), "accept": [{"life_at_least": {"seat": 1, "life": 5}}]})
    assert evaluate(high, result({}, {"life": 5})).passed
    assert not evaluate(high, result({}, {"life": 4})).passed
    pz3 = parse_puzzle({**base(), "accept": [{"survives": True}]})
    assert evaluate(pz3, result({}, {})).passed
    assert not evaluate(pz3, result({"lost": True}, {})).passed


def test_rules_go_to_the_bridge() -> None:
    assert "rules" not in parse_puzzle(base()).to_bridge()
    pz = parse_puzzle({**base(), "rules": {"ai_spell_timing": True}})
    assert pz.to_bridge()["rules"] == {"ai_spell_timing": True}
