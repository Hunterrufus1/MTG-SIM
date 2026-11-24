"""The FastAPI app. Run with ``mtgsim api`` (``uvicorn --factory app.api.main:create_app``).

The web app proxies ``/api/*`` here, so the browser sees one origin and the session cookie stays first-party.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from app.api import auth, decks, push, runs
from app.api.deps import CardIndexCache
from app.config import Settings, settings


def create_app(
    cfg: Settings | None = None,
    sessions: sessionmaker[Session] | None = None,
    enqueue: Callable[[int], Any] | None = None,
    http: Any = None,
) -> FastAPI:
    cfg = cfg or settings()
    if sessions is None:
        from app.db import session_factory

        sessions = session_factory()
    if enqueue is None:
        from app.workers.queue import enqueue_run

        def enqueue(run_id: int) -> Any:
            return enqueue_run(cfg.redis_url, run_id)

    app = FastAPI(title="mtg-sim", version="0.2.0")
    app.state.settings = cfg
    app.state.sessions = sessions
    app.state.enqueue = enqueue
    app.state.http = http or httpx.Client(
        timeout=20, headers={"User-Agent": "mtg-sim"}, follow_redirects=True
    )
    app.state.card_index = CardIndexCache()
    # game replays are large, repetitive JSON; gzip shrinks them about tenfold
    app.add_middleware(GZipMiddleware, minimum_size=2000)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        # JSON like every other error, so the web app can show it. The traceback still goes to the log.
        return JSONResponse(
            {"detail": f"Server error on {request.url.path}. Check the API logs for the traceback."},
            status_code=500,
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    for r in (auth.router, decks.router, runs.router, push.router):
        app.include_router(r)
    return app
