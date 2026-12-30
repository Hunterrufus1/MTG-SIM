"""Runs of any number of games, and runs that play as many games as fit in a time limit."""

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from conftest import Env, GamePool
from sqlalchemy import select
from test_api_runs import make_decks, play, start

from app.engine.bridge import BridgeError
from app.models import Game, Run
from app.models.base import utcnow
from app.runs import batch
from app.workers import jobs


class Clock:
    """Stands in for ``time`` where runs measure how long they've played."""

    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, s: float) -> None:
        self.now += s


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(batch, "time", c)
    monkeypatch.setattr(jobs, "time", c)
    return c


def takes(clock: Clock, seconds: float, also: Callable[[int], None] | None = None) -> Callable[[int], None]:
    def on_game(n: int) -> None:
        clock.now += seconds
        if also:
            also(n)

    return on_game


def timed(c: Any, ids: list[int], minutes: int, **extra: Any) -> Any:
    return c.post("/runs", json={"deck_ids": ids, "time_limit_minutes": minutes, **extra})


@pytest.mark.parametrize("games", [1, 37])
def test_any_number_of_games(env: Env, games: int) -> None:
    c = env.sign_in()
    run = start(c, make_decks(c), games=games).json()
    assert run["game_count"] == games and run["time_limit_s"] is None and run["mode"] == "batch"
    pool = GamePool()
    assert play(env, run["id"], pool) == "finished"
    got = c.get(f"/runs/{run['id']}").json()
    assert pool.played == got["games_done"] == games


def test_time_limit_input(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c)
    p = c.get("/rules/presets").json()
    assert p["max_games"] == 100_000 and p["max_minutes"] == 10_080
    for minutes in (0, -1, p["max_minutes"] + 1):
        assert timed(c, ids, minutes).status_code == 422, minutes
    assert timed(c, ids, 30, game_count=10).status_code == 422  # one or the other
    assert timed(c, ids, 30, mode="spectate").status_code == 422
    assert timed(c, ids, 30).json()["notify"] is False
    assert timed(c, ids, 60).json()["notify"] is True


def test_timed_run_plays_until_the_time_is_up(env: Env, clock: Clock) -> None:
    c = env.sign_in()
    run = timed(c, make_decks(c), 10, seed=5).json()
    assert run["time_limit_s"] == 600 and run["game_count"] == 0
    during: list[dict[str, Any]] = []

    def peek(n: int) -> None:
        if n == 3:
            during.append(c.get(f"/runs/{run['id']}").json())
            during.append(c.get(f"/runs/{run['id']}/stats").json()["stats"])
            assert c.get(f"/runs/{run['id']}/games/3/live").status_code == 200

    # games of 70 s: the 9th starts at 9:20, before the limit, so it is finished and counted
    assert play(env, run["id"], GamePool(on_game=takes(clock, 70, peek))) == "finished"
    assert during[0]["time_used_s"] == 140 and during[0]["games_done"] == 2
    assert during[1]["games_planned"] is None and during[1]["partial"] is True
    got = c.get(f"/runs/{run['id']}").json()
    assert got["games_done"] == got["game_count"] == 9
    assert got["time_used_s"] == 630 and got["games_per_hour"] == pytest.approx(9 * 3600 / 630, abs=0.1)
    rep = c.get(f"/runs/{run['id']}/stats").json()["stats"]
    assert rep["games"] == rep["games_planned"] == 9
    assert rep["seat_note"].startswith("9 games don't split evenly")
    assert c.get(f"/runs/{run['id']}/games/9/live").status_code == 404


def test_timed_run_plays_the_same_games_as_a_counted_one(env: Env, clock: Clock) -> None:
    c = env.sign_in()
    ids = make_decks(c)
    a = timed(c, ids, 5, seed=9).json()["id"]
    b = start(c, ids, games=5, seed=9).json()["id"]
    play(env, a, GamePool(on_game=takes(clock, 60)))
    play(env, b)
    with env.sessions() as s:

        def games(rid: int) -> list[Any]:
            q = select(Game.seed, Game.seat_order).where(Game.run_id == rid).order_by(Game.index)
            return [tuple(r) for r in s.execute(q)]

        assert len(games(a)) == 5 and games(a) == games(b)


def test_timed_run_resumes_with_the_time_it_had_left(env: Env, clock: Clock) -> None:
    """Time the app was closed doesn't count against the limit."""
    c = env.sign_in()
    run_id = timed(c, make_decks(c), 10).json()["id"]

    def close_app(n: int) -> None:
        if n == 5:
            jobs.SHUTTING_DOWN.set()

    try:
        assert play(env, run_id, GamePool(on_game=takes(clock, 60, close_app))) == "interrupted"
    finally:
        jobs.SHUTTING_DOWN.clear()
    clock.now += 50_000
    with env.sessions() as s:
        run = s.get(Run, run_id)
        assert run is not None and run.time_used_s == 240 and run.games_done == 4
        run.status = "queued"
        run.started_at = utcnow() - timedelta(hours=14)
        s.commit()
    pool = GamePool(on_game=takes(clock, 60))
    assert play(env, run_id, pool) == "finished"
    got = c.get(f"/runs/{run_id}").json()
    assert pool.played == 6 and got["games_done"] == 10 and got["time_used_s"] == 600
    assert got["games_per_hour"] == 60


def test_cancel_a_timed_run_keeps_its_games(env: Env, clock: Clock) -> None:
    c = env.sign_in()
    run_id = timed(c, make_decks(c), 60).json()["id"]

    def cancel(n: int) -> None:
        if n == 3:
            c.post(f"/runs/{run_id}/cancel")

    assert play(env, run_id, GamePool(on_game=takes(clock, 60, cancel))) == "cancelled"
    got = c.get(f"/runs/{run_id}").json()
    assert got["game_count"] == got["games_done"] == 3


def test_timed_run_gives_up_on_a_broken_engine(env: Env) -> None:
    """Every game fails at once: don't pile up failed games until the time is up."""

    class Broken(GamePool):
        def map_games(self, requests: Any, on_event: Any = None) -> Any:
            for req in requests:
                self.played += 1
                yield req, BridgeError("no Java")

    c = env.sign_in()
    run_id = timed(c, make_decks(c), 60).json()["id"]
    pool = Broken()
    assert play(env, run_id, pool) == "failed"
    assert pool.played == batch.GIVE_UP_AFTER
    assert "every game failed" in c.get(f"/runs/{run_id}").json()["error"]


def test_batch_needs_a_size(tmp_path: Path) -> None:
    from app.decks.parser import ParsedDeck
    from app.runs.rules import preset

    decks = [ParsedDeck(name=n, commanders=[], cards=[]) for n in "ab"]
    for games, limit in ((None, None), (5, 60.0)):
        with pytest.raises(ValueError, match="either"):
            batch.run_batch(
                GamePool(),  # type: ignore[arg-type]
                decks,
                preset("standard", "1v1"),
                games,
                1,
                tmp_path,
                time_limit_s=limit,
            )
