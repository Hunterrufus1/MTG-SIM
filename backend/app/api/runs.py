"""Rules presets, runs (start, list, progress, cancel), stats, games, and share links."""

from __future__ import annotations

import random
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.decks import RulesIn, check_deck, own_deck, rules_from
from app.api.deps import DB, Cards, Cfg, CurrentUser, new_token
from app.models import Game, Run, RunDeck, RunStats, ShareLink, User
from app.models.base import utcnow
from app.runs.batch import AI_VERSION
from app.runs.playlog import public_log, read_events
from app.runs.rules import preset
from app.runs.store import build_report, deck_from_snapshot

router = APIRouter(tags=["runs"])

RUN_SIZES = (10, 100, 1000)
DEEP_FROM = 1000


@router.get("/rules/presets")
def presets() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in ("standard", "duel"):
        out[name] = {fmt: preset(name, fmt).to_json() for fmt in ("4p", "1v1")}
    return {
        "presets": out,
        "options": {
            "starting_life": [20, 30, 40],
            "commander_damage": [0, 21],
            "banned_list": ["official", "duel", "none"],
            "turn_cap": [15, 20, 25, 30, 0],
        },
        "run_sizes": list(RUN_SIZES),
    }


class RunIn(BaseModel):
    deck_ids: list[int]
    rules: RulesIn = RulesIn()
    game_count: int
    mode: str = "batch"
    seed: int | None = Field(default=None, ge=1, lt=2**31)
    notify: bool | None = None
    force: bool = False  # start even if decks have validation errors


def run_out(run: Run) -> dict[str, Any]:
    return {
        "id": run.id,
        "status": run.status,
        "format": run.format,
        "mode": run.mode,
        "game_count": run.game_count,
        "games_done": run.games_done,
        "games_failed": run.games_failed,
        "decks": [
            {"slot": rd.slot, "name": rd.name, "deck_version_id": rd.deck_version_id} for rd in run.decks
        ],
        "rules": run.rules,
        "seed": run.seed,
        "notify": run.notify,
        "error": run.error,
        "ai_version": run.ai_version,
        "engine_version": run.engine_version,
        "created_at": run.created_at.isoformat(),
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


def deep_runs_today(db: Session, user: User) -> int:
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    n = db.scalar(
        select(func.count())
        .select_from(Run)
        .where(Run.user_id == user.id, Run.game_count >= DEEP_FROM, Run.created_at >= midnight)
    )
    return int(n or 0)


@router.post("/runs", status_code=201)
def start_run(
    body: RunIn, request: Request, db: DB, user: CurrentUser, cfg: Cfg, cards: Cards
) -> dict[str, Any]:
    if body.mode != "batch":
        raise HTTPException(422, "spectate and play modes arrive in a later phase; use mode 'batch'")
    if body.game_count not in RUN_SIZES:
        raise HTTPException(422, f"game_count must be one of {', '.join(map(str, RUN_SIZES))}")
    if len(body.deck_ids) not in (2, 4):
        raise HTTPException(422, "pick 2 or 4 decks")
    fmt = "4p" if len(body.deck_ids) == 4 else "1v1"
    rules = rules_from(body.rules, fmt)
    decks = [own_deck(db, user, did) for did in body.deck_ids]
    problems = []
    for slot, d in enumerate(decks):
        v = check_deck(deck_from_snapshot(d.versions[-1].snapshot), cards, rules)
        if v.errors:
            problems.append({"slot": slot, "deck": d.name, "errors": v.errors})
    if problems and not body.force:
        raise HTTPException(422, {"message": "some decks don't pass the rules", "decks": problems})
    if body.game_count >= DEEP_FROM and deep_runs_today(db, user) >= cfg.deep_runs_per_day:
        raise HTTPException(
            429,
            f"you've started {cfg.deep_runs_per_day} 1,000-game runs today; the limit resets at midnight UTC",
        )
    run = Run(
        user_id=user.id,
        format=fmt,
        rules=rules.to_json(),
        game_count=body.game_count,
        mode="batch",
        status="queued",
        notify=body.notify if body.notify is not None else body.game_count >= DEEP_FROM,
        ai_version=AI_VERSION,
        seed=body.seed or random.SystemRandom().randrange(1, 2**31),
    )
    names_seen: dict[str, int] = {}
    for slot, d in enumerate(decks):
        name = d.name
        names_seen[name] = names_seen.get(name, 0) + 1
        if names_seen[name] > 1:
            name = f"{name} ({names_seen[name]})"
        run.decks.append(RunDeck(deck_version_id=d.versions[-1].id, slot=slot, name=name))
    db.add(run)
    db.commit()
    enqueue: Callable[[int], Any] = request.app.state.enqueue
    try:
        enqueue(run.id)
    except Exception as e:
        run.status = "failed"
        run.error = "the run queue isn't reachable; try again shortly"
        db.commit()
        raise HTTPException(503, run.error) from e
    return run_out(run)


@router.get("/runs")
def list_runs(db: DB, user: CurrentUser, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    runs = db.scalars(
        select(Run)
        .where(Run.user_id == user.id)
        .order_by(Run.created_at.desc())
        .limit(min(limit, 200))
        .offset(offset)
    ).all()
    return [run_out(r) for r in runs]


def own_run(db: Session, user: User, run_id: int) -> Run:
    r = db.get(Run, run_id)
    if r is None or r.user_id != user.id:
        raise HTTPException(404, "no such run")
    return r


@router.get("/runs/{run_id}")
def get_run(run_id: int, db: DB, user: CurrentUser) -> dict[str, Any]:
    run = own_run(db, user, run_id)
    out = run_out(run)
    if run.status in ("queued",):
        ahead = db.scalar(
            select(func.count())
            .select_from(Run)
            .where(Run.status.in_(("queued", "running")), Run.created_at < run.created_at)
        )
        out["queue_position"] = int(ahead or 0)
    return out


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: int, db: DB, user: CurrentUser) -> dict[str, Any]:
    run = own_run(db, user, run_id)
    if run.status == "queued":
        run.status = "cancelled"
        run.finished_at = utcnow()
    elif run.status == "running":
        run.status = "cancelling"  # the worker stops after the games in progress
    elif run.status not in ("cancelling", "cancelled"):
        raise HTTPException(409, f"the run is already {run.status}")
    db.commit()
    return run_out(run)


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: int, db: DB, user: CurrentUser) -> None:
    run = own_run(db, user, run_id)
    if run.status in ("queued", "running", "cancelling"):
        raise HTTPException(409, "cancel the run before deleting it")
    db.delete(run)
    db.commit()


def run_stats(db: Session, run: Run) -> dict[str, Any]:
    if run.status in ("finished", "cancelled", "failed"):
        rs = db.get(RunStats, run.id)
        if rs is not None:
            return rs.stats
    rep, _ = build_report(db, run, with_cards=False)
    return rep


@router.get("/runs/{run_id}/stats")
def get_stats(run_id: int, db: DB, user: CurrentUser) -> dict[str, Any]:
    run = own_run(db, user, run_id)
    return {"run": run_out(run), "stats": run_stats(db, run)}


def game_summaries(db: Session, run: Run, limit: int, offset: int) -> dict[str, Any]:
    """Game summaries. Raw event logs (which include hands) never leave the server; see ``game_log``."""
    games = db.scalars(
        select(Game).where(Game.run_id == run.id).order_by(Game.index).limit(min(limit, 500)).offset(offset)
    ).all()
    return {
        "total": run.games_done + run.games_failed,
        "games": [
            {
                "id": g.id,
                "index": g.index,
                "seat_order": g.seat_order,
                "winner_slot": g.winner_slot,
                "win_turn": g.win_turn,
                "win_type": g.win_type,
                "end_reason": g.end_reason,
                "duration_ms": g.duration_ms,
                "error": g.error,
            }
            for g in games
        ],
    }


@router.get("/runs/{run_id}/games")
def list_games(run_id: int, db: DB, user: CurrentUser, limit: int = 100, offset: int = 0) -> dict[str, Any]:
    return game_summaries(db, own_run(db, user, run_id), limit, offset)


def game_log(db: Session, run: Run, index: int) -> dict[str, Any]:
    """One game's public play log: only what every player at the table saw (no hands, no draws named)."""
    g = db.scalar(select(Game).where(Game.run_id == run.id, Game.index == index))
    if g is None:
        raise HTTPException(404, "no such game")
    names_by_slot = {rd.slot: rd.name for rd in run.decks}
    names = [names_by_slot.get(slot, f"deck {slot + 1}") for slot in g.seat_order]
    out: dict[str, Any] = {
        "index": g.index,
        "seats": [
            {"seat": i, "slot": slot, "name": n}
            for i, (slot, n) in enumerate(zip(g.seat_order, names, strict=True))
        ],
        "winner_slot": g.winner_slot,
        "win_turn": g.win_turn,
        "win_type": g.win_type,
        "end_reason": g.end_reason,
        "turns": [],
        "available": False,
    }
    path = Path(g.log_uri) if g.log_uri else None
    if path is None or not path.is_file():
        return out
    out.update(public_log(read_events(path), names), available=True)
    return out


@router.get("/runs/{run_id}/games/{index}/log")
def get_game_log(run_id: int, index: int, db: DB, user: CurrentUser) -> dict[str, Any]:
    return game_log(db, own_run(db, user, run_id), index)


@router.post("/runs/{run_id}/share")
def share_run(run_id: int, db: DB, user: CurrentUser, cfg: Cfg) -> dict[str, str]:
    run = own_run(db, user, run_id)
    link = db.scalar(select(ShareLink).where(ShareLink.run_id == run.id, ShareLink.revoked_at.is_(None)))
    if link is None:
        link = ShareLink(run_id=run.id, token=new_token())
        db.add(link)
        db.commit()
    return {"token": link.token, "url": f"{cfg.web_url}/share/{link.token}"}


@router.delete("/runs/{run_id}/share", status_code=204)
def unshare_run(run_id: int, db: DB, user: CurrentUser) -> None:
    run = own_run(db, user, run_id)
    for link in db.scalars(
        select(ShareLink).where(ShareLink.run_id == run.id, ShareLink.revoked_at.is_(None))
    ):
        link.revoked_at = utcnow()
    db.commit()


@router.get("/share/{token}")
def shared(token: str, db: DB) -> dict[str, Any]:
    """A read-only report. No account details or seeds of other runs; game logs only in public form."""
    link = db.scalar(select(ShareLink).where(ShareLink.token == token, ShareLink.revoked_at.is_(None)))
    if link is None:
        raise HTTPException(404, "this link doesn't exist or was turned off")
    run = db.get(Run, link.run_id)
    if run is None:
        raise HTTPException(404, "this run was deleted")
    out = run_out(run)
    out.pop("error", None)
    return {"run": out, "stats": run_stats(db, run)}


def shared_run(db: Session, token: str) -> Run:
    link = db.scalar(select(ShareLink).where(ShareLink.token == token, ShareLink.revoked_at.is_(None)))
    run = db.get(Run, link.run_id) if link is not None else None
    if run is None:
        raise HTTPException(404, "this link doesn't exist or was turned off")
    return run


@router.get("/share/{token}/games")
def list_shared_games(token: str, db: DB, limit: int = 100, offset: int = 0) -> dict[str, Any]:
    out = game_summaries(db, shared_run(db, token), limit, offset)
    for g in out["games"]:
        g.pop("error", None)
    return out


@router.get("/share/{token}/games/{index}/log")
def get_shared_game_log(token: str, index: int, db: DB) -> dict[str, Any]:
    return game_log(db, shared_run(db, token), index)
