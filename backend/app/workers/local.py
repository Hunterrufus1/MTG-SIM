"""Plays queued runs one at a time on a background thread inside the app.

This replaces the Redis queue and separate worker process of the hosted site: the app is the only thing
playing runs on this computer, so a plain in-process queue is enough. Runs survive a restart because they
live in the database: when the app starts, ``recover`` puts back every run that was queued or playing.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.models import Run
from app.models.base import utcnow

log = logging.getLogger("mtgsim.runs")


def recover(sessions: sessionmaker[Session]) -> list[int]:
    """Runs a previous session of the app left unfinished, oldest first, made ready to play again.

    A run that was playing goes back to queued (the games it saved are kept, and it resumes after them);
    one that was being cancelled is marked cancelled."""
    ids: list[int] = []
    with sessions() as s:
        runs = s.scalars(
            select(Run).where(Run.status.in_(("queued", "running", "cancelling"))).order_by(Run.created_at)
        ).all()
        for run in runs:
            if run.status == "cancelling":
                run.status = "cancelled"
                run.finished_at = utcnow()
            else:
                run.status = "queued"
                ids.append(run.id)
        s.commit()
    return ids


class LocalRunner:
    """One thread, one run at a time, in the order they were started."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        cfg: Settings,
        execute: Callable[..., Any] | None = None,
    ) -> None:
        self.sessions = sessions
        self.cfg = cfg
        self._execute = execute
        self._queue: queue.Queue[int | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self.current: int | None = None

    def start(self) -> list[int]:
        """Start the thread and queue the runs left over from last time. Returns their ids."""
        leftover = recover(self.sessions)
        for rid in leftover:
            self._queue.put(rid)
        self._thread = threading.Thread(target=self._loop, name="mtgsim runs", daemon=True)
        self._thread.start()
        if leftover:
            log.info("resuming %s run(s) from last time: %s", len(leftover), leftover)
        return leftover

    def enqueue(self, run_id: int) -> None:
        self._queue.put(run_id)

    def stop(self, timeout: float = 10) -> None:
        self._queue.put(None)
        if self._thread is not None:
            self._thread.join(timeout)

    def _loop(self) -> None:
        execute = self._execute
        if execute is None:
            from app.workers.jobs import execute_run

            execute = execute_run
        while True:
            rid = self._queue.get()
            if rid is None:
                return
            self.current = rid
            try:
                execute(rid, sessions=self.sessions, cfg=self.cfg)
            except Exception:
                log.exception("run %s stopped with an error", rid)
            finally:
                self.current = None
