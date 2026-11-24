"""The job a worker runs for each queued run.

Workers keep one warm ``BridgePool`` for their whole life (``mtgsim worker`` uses RQ's SimpleWorker,
which doesn't fork per job), so a run doesn't pay Forge's start-up cost.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any, Protocol

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, settings
from app.models import Run
from app.models.base import utcnow
from app.runs.batch import GameRecord, run_batch
from app.runs.rules import Rules
from app.runs.store import run_decks, save_final_stats, save_game

log = logging.getLogger("mtgsim.worker")


class Pool(Protocol):
    engine_version: str

    def map_games(self, requests: Any, on_event: Any = None) -> Any: ...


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
        if run.status in ("cancelled", "cancelling", "finished", "failed"):
            if run.status == "cancelling":
                run.status = "cancelled"
                run.finished_at = utcnow()
                s.commit()
            return run.status
        run.status = "running"
        run.started_at = utcnow()
        s.commit()
        try:
            decks = run_decks(s, run)
            rules = Rules(**run.rules)
            the_pool = pool or warm_pool(cfg)
            run.engine_version = the_pool.engine_version
            s.commit()

            def progress(done: int, total: int, rec: GameRecord) -> None:
                save_game(s, run, rec)
                s.commit()

            def should_stop() -> bool:
                s.refresh(run, ["status"])
                return run.status in ("cancelling", "cancelled")

            res = run_batch(
                the_pool,  # type: ignore[arg-type]
                decks,
                rules,
                run.game_count,
                run.seed,
                cfg.storage_dir / "runs" / str(run.id),
                progress=progress,
                should_stop=should_stop,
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
