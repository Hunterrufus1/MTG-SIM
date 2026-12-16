"""The app itself: version, card data, engines and the data folder, for the home and Settings pages."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app import __version__
from app.api.deps import Cfg
from app.config import cpu_count, physical_cores, suggested_engines, total_memory_gb
from app.prefs import MAX_ENGINES, auto_update, engine_count, save
from app.updates import Updater

router = APIRouter(prefix="/app", tags=["app"])

REPO = "hunterrufus1/mtg-sim"


def engine_problem() -> str | None:
    """Why games can't be played, or None if the engine looks installed."""
    jar = os.environ.get("MTGSIM_BRIDGE_JAR")
    assets = os.environ.get("MTGSIM_FORGE_ASSETS")
    if not jar or not assets:
        return "The game engine isn't set up. Start the app with its launcher (MTG Sim or mtg-sim)."
    if not Path(jar).is_file():
        return f"The game engine is missing ({jar}). Download the app again."
    if not (Path(assets) / "res" / "cardsfolder").exists():
        return f"Forge's card scripts are missing ({assets}). Download the app again."
    return None


def card_status(request: Request) -> dict[str, Any]:
    sync = getattr(request.app.state, "card_sync", None)
    if sync is None:
        return {"cards": None, "aliases": None, "syncing": False, "step": None, "error": None}
    out: dict[str, Any] = sync.status()
    return out


@router.get("/status")
def status(request: Request, cfg: Cfg) -> dict[str, Any]:
    mem = total_memory_gb()
    runner = getattr(request.app.state, "runner", None)
    return {
        "version": __version__,
        "repo": REPO,
        "cards": card_status(request),
        "engine_problem": engine_problem(),
        "engines": engine_count(cfg),
        "engines_fixed": cfg.engines
        is not None,  # MTGSIM_BRIDGES is set, so the Settings page can't change it
        "suggested_engines": suggested_engines(),
        "max_engines": MAX_ENGINES,
        "cpus": physical_cores(),
        "threads": cpu_count(),
        "memory_gb": round(mem, 1) if mem is not None else None,
        "data_folder": str(cfg.home),
        "playing_run": runner.current if runner is not None else None,
        "auto_update": auto_update(cfg),
        "update": update_status(request),
    }


def updater(request: Request) -> Updater:
    u = getattr(request.app.state, "updater", None)
    if not isinstance(u, Updater):
        raise HTTPException(409, "the app can only update itself when it runs as the app")
    return u


def update_status(request: Request) -> dict[str, Any] | None:
    u = getattr(request.app.state, "updater", None)
    return u.status() if isinstance(u, Updater) else None


@router.post("/update/check", status_code=202)
def check_update(request: Request) -> dict[str, Any]:
    """Look for a new version now (it's also checked on start and every few hours)."""
    u = updater(request)
    if not u.allowed:
        raise HTTPException(409, "updates are off for this copy of the app")
    import threading

    threading.Thread(target=u.check, name="mtgsim update check", daemon=True).start()
    return u.status()


@router.post("/update/download", status_code=202)
def download_update(request: Request) -> dict[str, Any]:
    """Download the new version now (when updating automatically is off, or the last download failed)."""
    u = updater(request)
    if not u.available or not u.can_install:
        raise HTTPException(409, "there's no new version this copy can install")
    u.download()
    return u.status()


@router.post("/update/restart", status_code=202)
def restart_to_update(request: Request) -> dict[str, str]:
    """Close the app, install the downloaded version and start it."""
    u = updater(request)
    if u.state != "ready":
        raise HTTPException(409, "the new version isn't downloaded yet")
    stop = getattr(request.app.state, "quit", None)
    if stop is None:
        raise HTTPException(409, "this server can't be closed from the page")
    u.restart = True
    import threading

    threading.Timer(0.5, stop).start()  # answer first
    return {"status": "restarting"}


@router.post("/cards/update", status_code=202)
def update_cards(request: Request) -> dict[str, Any]:
    sync = getattr(request.app.state, "card_sync", None)
    if sync is None:
        raise HTTPException(409, "card data can only be updated from the app")
    sync.start()
    return card_status(request)


class SettingsIn(BaseModel):
    engines: int | None = Field(default=None, ge=1, le=MAX_ENGINES)
    auto_update: bool | None = None


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request, cfg: Cfg) -> dict[str, Any]:
    """Changes only the fields sent."""
    changes: dict[str, Any] = {}
    if "engines" in body.model_fields_set:
        if cfg.engines is not None:
            raise HTTPException(409, "the number of engines is set by MTGSIM_BRIDGES")
        changes["engines"] = body.engines  # None goes back to the suggestion for this computer
    if body.auto_update is not None:
        changes["auto_update"] = body.auto_update
    save(cfg.home, changes)
    u = getattr(request.app.state, "updater", None)
    if body.auto_update and isinstance(u, Updater) and u.state in ("idle", "error"):
        u.download()  # turned on with a new version out: fetch it now
    return status(request, cfg)


@router.post("/quit", status_code=202)
def quit_app(request: Request) -> dict[str, str]:
    """Close the app (its window, the engines and the web server)."""
    stop = getattr(request.app.state, "quit", None)
    if stop is None:
        raise HTTPException(409, "this server can't be closed from the page")
    import threading

    threading.Timer(0.5, stop).start()  # answer first
    return {"status": "closing"}
