from datetime import timedelta
from typing import Any

from conftest import Env, GamePool
from sqlalchemy import func, select
from test_api_runs import make_decks, start

from app.models import Game, Run
from app.models.base import utcnow
from app.workers.jobs import STALE_AFTER, execute_run, is_stale
from app.workers.local import recover


class Crash(Exception):
    pass


class CrashingPool(GamePool):
    """Plays ``crash_after`` games, then dies the way a killed worker would (mid-run, no cleanup)."""

    def __init__(self, crash_after: int) -> None:
        super().__init__()
        self.crash_after = crash_after

    def map_games(self, requests: Any, on_event: Any = None) -> Any:
        for i, item in enumerate(super().map_games(requests, on_event)):
            if i == self.crash_after:
                raise Crash()
            yield item


def kill_worker(env: Env, run_id: int, minutes_ago: float) -> None:
    """Leave the run as a dead worker would: still 'running', last heartbeat some time ago."""
    with env.sessions() as s:
        run = s.get(Run, run_id)
        assert run is not None
        run.status = "running"
        run.finished_at = None
        run.error = None
        run.heartbeat_at = utcnow() - timedelta(minutes=minutes_ago)
        s.commit()


def test_resume_plays_only_the_missing_games(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c)
    run = start(c, ids, games=10, seed=5).json()
    # the "crash" is caught by the job and marks the run failed; turn it back into a dead worker's run
    assert execute_run(run["id"], env.sessions, CrashingPool(4), env.cfg) == "failed"
    kill_worker(env, run["id"], minutes_ago=60)
    with env.sessions() as s:
        assert s.scalar(select(func.count()).select_from(Game).where(Game.run_id == run["id"])) == 4

    pool = GamePool()
    assert execute_run(run["id"], env.sessions, pool, env.cfg) == "finished"
    assert pool.played == 6  # only the 6 missing games
    with env.sessions() as s:
        idx = s.scalars(select(Game.index).where(Game.run_id == run["id"]).order_by(Game.index)).all()
        assert list(idx) == list(range(10))
    got = c.get(f"/runs/{run['id']}").json()
    assert got["games_done"] == 10 and got["status"] == "finished"

    # the same seed played in one go gives the same seat orders game by game
    again = start(c, ids, games=10, seed=5).json()
    execute_run(again["id"], env.sessions, GamePool(), env.cfg)
    with env.sessions() as s:

        def seats(rid: int) -> list[Any]:
            return list(s.scalars(select(Game.seat_order).where(Game.run_id == rid).order_by(Game.index)))

        assert seats(run["id"]) == seats(again["id"])


def test_live_run_is_not_taken_over(env: Env) -> None:
    c = env.sign_in()
    run = start(c, make_decks(c)).json()
    kill_worker(env, run["id"], minutes_ago=1)  # heartbeat is recent: another worker is on it
    pool = GamePool()
    assert execute_run(run["id"], env.sessions, pool, env.cfg) == "busy"
    assert pool.played == 0


def test_recover_runs_when_the_app_starts(env: Env) -> None:
    """The app is the only thing playing runs, so whatever was playing when it closed plays again."""
    c = env.sign_in()
    ids = make_decks(c)
    stale = start(c, ids).json()["id"]
    recent = start(c, ids).json()["id"]
    queued = start(c, ids).json()["id"]
    cancelling = start(c, ids).json()["id"]
    finished = start(c, ids).json()["id"]
    kill_worker(env, stale, minutes_ago=60)
    kill_worker(env, recent, minutes_ago=2)
    kill_worker(env, cancelling, minutes_ago=60)
    with env.sessions() as s:
        for rid, status in ((cancelling, "cancelling"), (finished, "finished")):
            r = s.get(Run, rid)
            assert r is not None
            r.status = status
        s.commit()
    assert recover(env.sessions) == [stale, recent, queued]
    for rid in (stale, recent, queued):
        assert c.get(f"/runs/{rid}").json()["status"] == "queued"
    assert c.get(f"/runs/{cancelling}").json()["status"] == "cancelled"
    assert c.get(f"/runs/{finished}").json()["status"] == "finished"
    # a recovered run resumes after the games it saved
    assert execute_run(recent, env.sessions, GamePool(), env.cfg) == "finished"


def test_is_stale() -> None:
    now = utcnow()
    r = Run(status="running", heartbeat_at=now - STALE_AFTER - timedelta(seconds=1))
    assert is_stale(r, now)
    r.heartbeat_at = now - timedelta(minutes=1)
    assert not is_stale(r, now)
    assert is_stale(Run(status="running"), now)
