"""The FastAPI app. ``create_app`` is the API; ``create_local_app`` is what ``mtgsim app`` serves: the API
under ``/api``, the built web app at ``/``, the background run queue, the card data download and updates.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from app import __version__
from app.api import decks, local, runs
from app.api.deps import CardIndexCache
from app.config import Settings, settings
from app.updates import Updater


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
        from app.workers.local import LocalRunner

        runner = LocalRunner(sessions, cfg)
        enqueue = runner.enqueue
    else:
        runner = None

    app = FastAPI(title="mtg-sim", version=__version__)
    app.state.settings = cfg
    app.state.sessions = sessions
    app.state.enqueue = enqueue
    app.state.runner = runner
    app.state.card_sync = None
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
        return {"status": "ok", "app": "mtg-sim"}

    for r in (decks.router, runs.router, local.router):
        app.include_router(r)
    return app


LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")


def _host_only(value: str) -> str:
    """``host`` from ``host:port`` (IPv6 hosts keep their brackets)."""
    if value.startswith("["):
        return value.split("]", 1)[0] + "]"
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


def make_updater(cfg: Settings) -> Updater:
    import os

    from app.api.local import REPO
    from app.prefs import auto_update
    from app.updates import detect_install, updates_allowed

    return Updater(
        cfg.home,
        __version__,
        REPO,
        auto=lambda: auto_update(cfg),
        install=detect_install(),
        allowed=updates_allowed(__version__, os.environ),
    )


def page_cache_control(path: str) -> str:
    """Pages and their data files are checked with the server on every load (an update swaps them for new
    ones, and a cached old page asks for script files the new version no longer has); the scripts and styles
    under /_next/static/ have the build's hash in their names, so they never change."""
    if path.startswith("/_next/static/"):
        return "public, max-age=31536000, immutable"
    return "no-cache"


def create_local_app(cfg: Settings | None = None, start_background: bool = True) -> FastAPI:
    """The downloaded app: one process serving the web pages and the API on this computer only."""
    from contextlib import asynccontextmanager

    from fastapi.staticfiles import StaticFiles
    from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
    from starlette.responses import Response

    from app.cards.setup import CardSync
    from app.models.base import make_engine

    cfg = cfg or settings()
    db = make_engine(cfg.database_url)
    api = create_app(cfg, sessionmaker(db, expire_on_commit=False))
    api.state.card_sync = CardSync(db, cfg.home / "scryfall", on_done=lambda: api.state.card_index.set(None))
    api.state.updater = make_updater(cfg)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> Any:
        if start_background:
            if api.state.runner is not None:
                api.state.runner.start()
            if api.state.card_sync.status()["cards"] == 0:
                api.state.card_sync.start()  # first launch
            api.state.updater.start()
        yield
        api.state.updater.stop()
        from app.workers.jobs import close_pool

        close_pool()

    outer = FastAPI(title="mtg-sim", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)

    async def guard(request: Request, call_next: RequestResponseEndpoint) -> Response:
        # The app has no sign-in, so it answers only pages on this computer: a Host header naming another
        # site (DNS rebinding) or a change sent from another site's page (cross-site request) is refused.
        host = _host_only(request.headers.get("host", ""))
        if host not in LOCAL_HOSTS:
            return JSONResponse({"detail": "mtg-sim only answers on this computer"}, status_code=403)
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin is not None:
            o = origin.split("://", 1)[-1]
            if _host_only(o) not in LOCAL_HOSTS:
                return JSONResponse({"detail": "requests from other sites are refused"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        if not request.url.path.startswith("/api") and "cache-control" not in response.headers:
            response.headers["Cache-Control"] = page_cache_control(request.url.path)
        return response

    outer.add_middleware(BaseHTTPMiddleware, dispatch=guard)
    outer.mount("/api", api)
    outer.state.api = api
    if cfg.web_dir is not None and cfg.web_dir.is_dir():
        outer.mount("/", StaticFiles(directory=cfg.web_dir, html=True), name="web")
    return outer
