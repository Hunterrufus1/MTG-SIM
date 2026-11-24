"""The Redis queue (RQ). One queue, ``runs``; each job is ``execute_run(run_id)``."""

from __future__ import annotations

from typing import Any

QUEUE = "runs"


def redis_connection(url: str) -> Any:
    from redis import Redis

    return Redis.from_url(url)


def enqueue_run(redis_url: str, run_id: int) -> str:
    from rq import Queue

    q = Queue(QUEUE, connection=redis_connection(redis_url))
    job = q.enqueue("app.workers.jobs.execute_run", run_id, job_timeout=-1, result_ttl=86400)
    return str(job.id)


def work(redis_url: str, burst: bool = False) -> None:
    """Run a worker in this process (no fork per job, so the bridge pool stays warm)."""
    from rq import Queue, SimpleWorker

    from app.db import session_factory
    from app.workers.jobs import recover_runs

    conn = redis_connection(redis_url)
    q = Queue(QUEUE, connection=conn)
    if q.count == 0:
        # nothing waiting in Redis: pick up runs a previous worker or a Redis restart left behind
        recover_runs(session_factory(), lambda rid: enqueue_run(redis_url, rid))
    SimpleWorker([Queue(QUEUE, connection=conn)], connection=conn).work(burst=burst)
