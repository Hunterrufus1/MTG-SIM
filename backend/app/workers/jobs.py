"""The job a worker runs for each queued run.

Workers keep one warm ``BridgePool`` for their whole life (``mtgsim worker`` uses RQ's SimpleWorker,
which doesn't fork per job), so a run doesn't pay Forge's start-up cost.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, settings
from app.models import Game, Run
from app.models.base import utcnow
from app.runs.batch import GameRecord, run_batch, uses_flat_mc
from app.runs.rules import Rules
from app.runs.store import run_decks, save_final_stats, save_game

STALE_AFTER = timedelta(minutes=15)  # a game takes at most max_seconds (10 min) plus saving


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


def recover_runs(sessions: sessionmaker[Session], enqueue: Callable[[int], Any]) -> list[int]:
    """Re-queue runs a dead worker left behind. Called when a worker starts.

    Queued runs are re-queued too, in case Redis lost its queue; a run that ends up queued twice is
    still played once, because ``execute_run`` claims it atomically."""
    requeued = []
    with sessions() as s:
        for run in s.scalars(select(Run).where(Run.status.in_(("queued", "running", "cancelling")))):
            if run.status == "cancelling" and is_stale(run):
                run.status = "cancelled"
                run.finished_at = utcnow()
            elif run.status == "queued" or (run.status == "running" and is_stale(run)):
                requeued.append(run.id)
        s.commit()
    requeued.sort()  # oldest first, the order they were queued in
    for rid in requeued:
        enqueue(rid)
    return requeued


log = logging.getLogger("mtgsim.worker")


class Pool(Protocol):
    engine_version: str

    def map_games(self, requests: Any, on_event: Any = None) -> Any: ...

    def abort(self) -> None: ...


_pool: Any = None
_pool_lock = threading.Lock()


def warm_pool(cfg: Settings) -> Any:
    """The worker's bridge pool, started on first use."""
    global _pool
    with _pool_lock:
        if _pool is None:
            from app.engine.bridge import BridgeConfig, BridgePool

            logs = cfg.storage_dir / "bridge-logs"
            logs.mkdir(parents=True, exist_ok=True)
            _pool = BridgePool(BridgeConfig.from_env(), cfg.bridges, stderr_dir=logs)
        return _pool


def execute_run(
    run_id: int,
    sessions: sessionmaker[Session] | None = None,
    pool: Pool | None = None,
    cfg: Settings | None = None,
    notify: Callable[[Session, Settings, Run], None] | None = None,
) -> str:
    """Play a run's games, saving each as it finishes. Returns the run's final status."""
    from app.db import session_factory
    from app.notify.runs import notify_run_finished

    cfg = cfg or settings()
    sessions = sessions or session_factory()
    notify = notify or notify_run_finished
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
            s.commit()

            def progress(done: int, total: int, rec: GameRecord) -> None:
                save_game(s, run, rec)
                run.heartbeat_at = utcnow()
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
                run.game_count,
                run.seed,
                cfg.storage_dir / "runs" / str(run.id),
                progress=progress,
                should_stop=should_stop,
                skip=played,
                ai_flat_mc=uses_flat_mc(run.ai_version),
            )
            run.seat_note = res.seat_note
            save_final_stats(s, run)
            run.status = "cancelled" if res.stopped else "finished"
            if run.games_done == 0 and not res.stopped:
                run.status = "failed"
                run.error = "every game failed; see the bridge logs"
            run.finished_at = utcnow()
            s.commit()
        except Exception as e:
            log.exception("run %s failed", run_id)
            s.rollback()
            s.refresh(run)
            run.status = "failed"
            run.error = f"{type(e).__name__}: {e}"
            run.finished_at = utcnow()
            s.commit()
        if run.notify and run.status in ("finished", "failed"):
            try:
                notify(s, cfg, run)
                s.commit()
            except Exception:
                log.exception("notifying for run %s failed", run_id)
                s.rollback()
        return run.status
