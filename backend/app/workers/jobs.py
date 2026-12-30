"""The job the app runs for each queued run (see ``app.workers.local``).

The app keeps one warm ``BridgePool`` between runs, so a run doesn't pay Forge's start-up cost. It is
restarted only when the number of engines changes on the Settings page.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, settings
from app.models import Game, Run
from app.models.base import utcnow
from app.prefs import engine_count
from app.runs.batch import GameRecord, run_batch, uses_flat_mc
from app.runs.rules import Rules
from app.runs.store import run_decks, save_final_stats, save_game

# a game takes at most the bridge's wall-clock backstop (3 x max_seconds, 30 min) plus saving
STALE_AFTER = timedelta(minutes=35)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def is_stale(run: Run, now: datetime | None = None) -> bool:
    """A running run whose worker stopped saving games (it died, or the machine restarted)."""
    beat = run.heartbeat_at or run.started_at
    return beat is None or _aware(beat) < (now or utcnow()) - STALE_AFTER


def _claimable(run: Run) -> ColumnElement[bool]:
    """Queued, or running with a stale heartbeat. Checked in the UPDATE, so only one worker wins."""
    if run.status == "queued":
        return Run.status == "queued"
    cutoff = utcnow() - STALE_AFTER
    beat = func.coalesce(Run.heartbeat_at, Run.started_at)
    return and_(Run.status == "running", or_(beat.is_(None), beat < cutoff))


log = logging.getLogger("mtgsim.worker")


class Pool(Protocol):
    engine_version: str

    def map_games(self, requests: Any, on_event: Any = None) -> Any: ...

    def abort(self) -> None: ...


_pool: Any = None
_pool_lock = threading.Lock()
# Set when the app is closing: games cut short then are not saved as failed, and the run keeps its
# "running" status so the next start resumes it.
SHUTTING_DOWN = threading.Event()


def warm_pool(cfg: Settings) -> Any:
    """The app's bridge pool, started on first use and restarted when the engine count changes."""
    global _pool
    size = engine_count(cfg)
    with _pool_lock:
        if _pool is not None and _pool.size != size:
            _pool.close()
            _pool = None
        if _pool is None:
            from app.engine.bridge import BridgeConfig, BridgePool

            logs = cfg.storage_dir / "bridge-logs"
            logs.mkdir(parents=True, exist_ok=True)
            _pool = BridgePool(BridgeConfig.from_env(), size, stderr_dir=logs)
        return _pool


def close_pool() -> None:
    """Stop every engine (the app is closing)."""
    global _pool
    SHUTTING_DOWN.set()
    with _pool_lock:
        if _pool is not None:
            _pool.abort()
            _pool.close()
            _pool = None


def execute_run(
    run_id: int,
    sessions: sessionmaker[Session] | None = None,
    pool: Pool | None = None,
    cfg: Settings | None = None,
) -> str:
    """Play a run's games, saving each as it finishes. Returns the run's final status."""
    from app.db import session_factory

    cfg = cfg or settings()
    sessions = sessions or session_factory()
    with sessions() as s:
        found = s.get(Run, run_id)
        if found is None:
            log.warning("run %s not found", run_id)
            return "missing"
        run: Run = found
        if run.status == "cancelling":
            run.status = "cancelled"
            run.finished_at = utcnow()
            s.commit()
            return run.status
        if run.status == "running" and not is_stale(run):
            log.warning("run %s is already running on another worker", run_id)
            return "busy"
        if run.status not in ("queued", "running"):
            return run.status
        # claim it: only one worker wins, even if the run was enqueued twice
        claimed = s.execute(
            update(Run)
            .where(Run.id == run.id, _claimable(run))
            .values(status="running", heartbeat_at=utcnow(), started_at=run.started_at or utcnow())
        )
        s.commit()
        if claimed.rowcount != 1:  # type: ignore[attr-defined]
            return "busy"
        s.refresh(run)
        played = set(s.scalars(select(Game.index).where(Game.run_id == run.id)).all())
        if played:
            log.info("resuming run %s after %s saved games", run_id, len(played))
        try:
            decks = run_decks(s, run)
            rules = Rules(**run.rules)
            the_pool = pool or warm_pool(cfg)
            run.engine_version = the_pool.engine_version
            run.heartbeat_at = utcnow()  # the clock of a timed run starts once the engines are up
            s.commit()
            used_before, began = run.time_used_s, time.monotonic()
            timed = run.time_limit_s is not None

            def progress(done: int, total: int | None, rec: GameRecord) -> None:
                if SHUTTING_DOWN.is_set():
                    return
                save_game(s, run, rec)
                run.heartbeat_at = utcnow()
                run.time_used_s = used_before + round(time.monotonic() - began)
                s.commit()

            def should_stop() -> bool:
                # called from the batch's stop watcher thread too, so it uses its own session
                with sessions() as s2:
                    status = s2.scalar(select(Run.status).where(Run.id == run_id))
                return status in ("cancelling", "cancelled")

            res = run_batch(
                the_pool,  # type: ignore[arg-type]
                decks,
                rules,
                None if timed else run.game_count,
                run.seed,
                cfg.storage_dir / "runs" / str(run.id),
                progress=progress,
                should_stop=should_stop,
                skip=played,
                ai_flat_mc=uses_flat_mc(run.ai_version),
                time_limit_s=None if run.time_limit_s is None else run.time_limit_s - used_before,
            )
            if SHUTTING_DOWN.is_set():
                return "interrupted"
            run.seat_note = res.seat_note
            if timed:
                run.game_count = run.games_done + run.games_failed
            save_final_stats(s, run)
            run.status = "cancelled" if res.stopped else "finished"
            if run.games_done == 0 and not res.stopped:
                run.status = "failed"
                run.error = "every game failed; see the bridge logs"
            run.finished_at = utcnow()
            s.commit()
        except Exception as e:
            if SHUTTING_DOWN.is_set():
                return "interrupted"
            log.exception("run %s failed", run_id)
            s.rollback()
            s.refresh(run)
            run.status = "failed"
            run.error = f"{type(e).__name__}: {e}"
            run.finished_at = utcnow()
            s.commit()
        return run.status
