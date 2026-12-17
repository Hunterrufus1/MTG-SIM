import math

import pytest

from app.stats.core import (
    by_seat,
    draw_rate,
    elimination_order,
    game_length,
    mulligans,
    report,
    wilson,
    win_rates,
    win_turns,
    win_types,
)
from app.stats.model import GameSummary, PlayerSummary, summarize, win_type


def g(
    i: int,
    order: tuple[int, ...],
    winner: int | None,
    rnd: int | None,
    wtype: str | None = "combat",
    mulls: tuple[int, ...] | None = None,
    out: dict[int, int] | None = None,
) -> GameSummary:
    """A game: order = seat -> slot, out = slot -> elimination order."""
    mulls = mulls or tuple(0 for _ in order)
    out = out or {}
    players = tuple(
        PlayerSummary(
            slot=slot,
            seat=seat,
            mulligans=mulls[slot],
            won=slot == winner,
            final_life=0,
            elimination_order=out.get(slot),
        )
        for seat, slot in enumerate(order)
    )
    return GameSummary(
        i,
        i,
        order,
        "win" if winner is not None else "turn_cap",
        winner,
        rnd,
        rounds=rnd or 25,
        duration_ms=1000 * (i + 1),
        players=players,
        win_type=wtype if winner is not None else None,
    )


def test_wilson_known_values() -> None:
    r = wilson(5, 10)
    assert r.rate == 0.5
    assert r.low == pytest.approx(0.2366, abs=1e-4)
    assert r.high == pytest.approx(0.7634, abs=1e-4)
    zero = wilson(0, 20)
    assert zero.low == 0.0 and zero.high == pytest.approx(0.1611, abs=1e-4)
    assert wilson(0, 0).high == 1.0
    with pytest.raises(ValueError):
        wilson(3, 2)


TWO = [
    g(0, (0, 1), 0, 8),
    g(1, (1, 0), 0, 10),
    g(2, (0, 1), 1, 6),
    g(3, (1, 0), None, None),
]


def test_win_rates_count_draws_as_games() -> None:
    rates = win_rates(TWO, 2)
    assert (rates[0].successes, rates[0].trials) == (2, 4)
    assert (rates[1].successes, rates[1].trials) == (1, 4)
    assert draw_rate(TWO).successes == 1


def test_win_turns() -> None:
    wt = win_turns(TWO, 2)
    assert wt["all"].mean == 8.0 and wt["all"].median == 8.0
    assert wt["all"].histogram == {6: 1, 8: 1, 10: 1}
    assert wt["by_slot"][0].mean == 9.0
    assert wt["by_slot"][1].count == 1


def test_by_seat() -> None:
    bs = by_seat(TWO, 2)
    # slot 0 in seat 0: games 0 and 2 -> won game 0
    assert (bs["table"][0][0].successes, bs["table"][0][0].trials) == (1, 2)
    # slot 0 in seat 1: games 1 and 3 -> won game 1
    assert (bs["table"][0][1].successes, bs["table"][0][1].trials) == (1, 2)
    # first seat won games 0 only (game 1 winner slot 0 sat in seat 1; game 2 slot 1 sat in seat 1)
    assert bs["first_seat"].successes == 1
    assert bs["first_seat_advantage"] == pytest.approx(0.25 - 0.5)


def test_win_types_share_of_wins() -> None:
    games = [g(0, (0, 1), 0, 5, "combat"), g(1, (0, 1), 1, 5, "alt_win"), g(2, (0, 1), 0, 5, "combat")]
    wt = win_types(games)
    assert wt["combat"].successes == 2 and wt["combat"].trials == 3
    assert wt["alt_win"].successes == 1
    assert wt["poison"].successes == 0


FOUR = [
    g(0, (0, 1, 3, 2), 0, 9, out={1: 1, 2: 2, 3: 3}),
    g(1, (1, 2, 0, 3), 1, 11, out={0: 1, 3: 2, 2: 3}),
    g(2, (2, 3, 1, 0), None, None, out={3: 1}),
]


def test_elimination_order() -> None:
    eo = elimination_order(FOUR, 4)
    assert eo[1]["out_1"].successes == 1
    assert eo[3]["out_1"].successes == 1 and eo[3]["out_2"].successes == 1 and eo[3]["out_3"].successes == 1
    assert eo[0]["out_1"].trials == 3
    assert set(eo[0]) == {"out_1", "out_2", "out_3"}


def test_mulligans_and_length() -> None:
    games = [g(0, (0, 1), 0, 5, mulls=(0, 2)), g(1, (1, 0), 1, 7, mulls=(1, 0))]
    m = mulligans(games, 2)
    assert m[0]["mean"] == 0.5 and m[0]["keep_7"].successes == 1
    assert m[1]["mean"] == 1.0 and m[1]["keep_7"].successes == 1
    gl = game_length(games)
    assert gl["mean_rounds"] == 6.0 and gl["mean_seconds"] == 1.5


def test_report_sections_follow_game_count() -> None:
    small = report(FOUR, ["A", "B", "C", "D"])
    assert small["rough"] is True
    assert "by_seat" not in small
    assert "elimination_order" in small
    assert small["win_rate"][0]["successes"] == 1
    big = report([TWO[i % 4] for i in range(100)], ["A", "B"])
    assert big["rough"] is False and "by_seat" in big and "elimination_order" not in big
    assert math.isclose(big["expected_win_rate"], 0.5)


def _result(players: list[dict], winner_seat: int | None = 0, cond: str = "AllOpponentsLost") -> dict:
    return {
        "seed": 1,
        "seat_order": [2, 0],
        "end_reason": "win",
        "winner_seat": winner_seat,
        "winner_slot": 2 if winner_seat == 0 else None,
        "win_round": 7,
        "rounds": 7,
        "duration_ms": 5,
        "win_condition": cond,
        "players": players,
    }


def test_win_type_from_result() -> None:
    combat = _result(
        [
            {"seat": 0, "slot": 2, "won": True},
            {
                "seat": 1,
                "slot": 0,
                "elimination_order": 1,
                "elimination_round": 7,
                "elimination_cause": "LifeReachedZero",
                "last_loss_combat": True,
                "eliminated_by_seat": 0,
            },
        ]
    )
    assert win_type(combat) == "combat"
    s = summarize(0, combat)
    assert s.win_type == "combat" and s.winner_slot == 2
    assert s.player(0).eliminated_by_slot == 2
    drain = _result(
        [
            {"seat": 0, "slot": 2, "won": True},
            {
                "seat": 1,
                "slot": 0,
                "elimination_order": 1,
                "elimination_round": 7,
                "elimination_cause": "LifeReachedZero",
                "last_loss_combat": False,
            },
        ]
    )
    assert win_type(drain) == "noncombat"
    alt = _result(
        [{"seat": 0, "slot": 2, "won": True, "alt_win_source": "Thassa's Oracle"}, {"seat": 1, "slot": 0}],
        cond="WinsGameSpellEffect",
    )
    assert win_type(alt) == "alt_win"
    cmdr = _result(
        [
            {"seat": 0, "slot": 2, "won": True},
            {
                "seat": 1,
                "slot": 0,
                "elimination_order": 1,
                "elimination_round": 7,
                "elimination_cause": "CommanderDamage",
            },
        ]
    )
    assert win_type(cmdr) == "commander_damage"
    assert win_type(_result([], winner_seat=None)) is None


def test_simultaneous_eliminations_pick_most_specific() -> None:
    res = {
        "winner_seat": 0,
        "players": [
            {"seat": 0, "won": True},
            {
                "seat": 1,
                "elimination_order": 2,
                "elimination_round": 9,
                "elimination_cause": "LifeReachedZero",
                "last_loss_combat": True,
            },
            {"seat": 2, "elimination_order": 3, "elimination_round": 9, "elimination_cause": "Poisoned"},
            {"seat": 3, "elimination_order": 1, "elimination_round": 4, "elimination_cause": "Milled"},
        ],
    }
    assert win_type(res) == "poison"


def test_combo_stats_count_games_rounds_and_wins_with_and_without() -> None:
    from dataclasses import replace

    from app.stats.core import combo_stats

    twin = ("Pestermite", "Splinter Twin")
    games = []
    for i, (winner, assembled_round) in enumerate([(0, 4), (0, 6), (1, None), (0, None), (1, 5)]):
        game = g(i, (0, 1), winner, 8)
        players = tuple(
            replace(p, combos=((twin[::-1], assembled_round),))
            if p.slot == 0 and assembled_round is not None
            else p
            for p in game.players
        )
        games.append(replace(game, players=players))
    rows = combo_stats(games, [[list(twin), ["Sol Ring", "Basalt Monolith"]], []])
    assert len(rows) == 2 and rows[1] == []
    twin_row, never = rows[0]
    assert twin_row["cards"] == list(twin)
    # assembled in 3 of 5 games (card order doesn't matter), first in rounds 4, 6 and 5
    assert (twin_row["assembled"].successes, twin_row["assembled"].trials) == (3, 5)
    assert twin_row["round"].mean == 5 and twin_row["round"].median == 5
    # won 2 of the 3 games with it, 1 of the 2 without
    assert (twin_row["win_rate_assembled"].successes, twin_row["win_rate_assembled"].trials) == (2, 3)
    assert (twin_row["win_rate_not_assembled"].successes, twin_row["win_rate_not_assembled"].trials) == (1, 2)
    assert never["assembled"].successes == 0 and never["round"].count == 0


def test_report_has_combos_only_when_a_deck_lists_some() -> None:
    games = [g(0, (0, 1), 0, 5)]
    assert "combos" not in report(games, ["A", "B"])
    assert "combos" not in report(games, ["A", "B"], combos=[[], []])
    rep = report(games, ["A", "B"], combos=[[["X", "Y"]], []])
    assert rep["combos"][0][0]["assembled"]["successes"] == 0


def test_summarize_reads_assembled_combos() -> None:
    result = {
        "seed": 1,
        "seat_order": [1, 0],
        "end_reason": "win",
        "winner_slot": 1,
        "players": [
            {"slot": 1, "seat": 0, "won": True, "combos_assembled": [{"cards": ["A", "B"], "round": 3}]},
            {"slot": 0, "seat": 1},
        ],
    }
    s = summarize(0, result)
    assert s.player(1).combos == ((("A", "B"), 3),)
    assert s.player(0).combos == ()
