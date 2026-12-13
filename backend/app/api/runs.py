"""Rules presets, runs (start, list, progress, cancel), stats, games, and share links."""

from __future__ import annotations

import json
import random
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.api.decks import RulesIn, check_deck, deck_hints, own_deck, rules_from
from app.api.deps import DB, Cards, Cfg, CurrentUser, new_token
from app.config import Settings
from app.models import (
    CardGameStat,
    DeckVersion,
    Game,
    GamePlayer,
    Notification,
    Run,
    RunDeck,
    RunStats,
    ShareLink,
    User,
)
from app.models.base import utcnow
from app.runs.batch import ai_version, live_path, uses_flat_mc
from app.runs.playlog import public_log, read_events
from app.runs.replay import replay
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
    look_ahead: bool = False  # Forge's Monte Carlo look-ahead: fewer blunders, slower games
    force: bool = False  # start even if decks have validation errors


def run_hints(hints: dict[str, Any] | None) -> dict[str, Any] | None:
    """The themes and card tags a run passes to the engine, or None when the deck has none."""
    h = deck_hints(hints)
    return h if h["themes"] or h["cards"] else None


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
            {
                "slot": rd.slot,
                "name": rd.name,
                "deck_version_id": rd.deck_version_id,
                "archetype_override": rd.archetype_override,
                "hints": rd.hints,
                "plan": rd.plan,
            }
            for rd in run.decks
        ],
        "rules": run.rules,
        "seed": run.seed,
        "notify": run.notify,
        "error": run.error,
        "ai_version": run.ai_version,
        "uses_hints": any(rd.hints or rd.archetype_override for rd in run.decks),
        "look_ahead": uses_flat_mc(run.ai_version),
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
    if body.mode not in ("batch", "spectate"):
        raise HTTPException(422, "play mode arrives in a later phase; use mode 'batch' or 'spectate'")
    if body.mode == "spectate" and body.game_count != 1:
        raise HTTPException(422, "a spectate run plays one game")
    if body.mode == "batch" and body.game_count not in RUN_SIZES:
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
    # 0 means no limit (John, 2026-11-25); a hosted site can set MTGSIM_DEEP_RUNS_PER_DAY
    limit = cfg.deep_runs_per_day
    if limit > 0 and body.game_count >= DEEP_FROM and deep_runs_today(db, user) >= limit:
        raise HTTPException(
            429,
            f"you've started {cfg.deep_runs_per_day} 1,000-game runs today; the limit resets at midnight UTC",
        )
    run = Run(
        user_id=user.id,
        format=fmt,
        rules=rules.to_json(),
        game_count=body.game_count,
        mode=body.mode,
        status="queued",
        notify=body.notify if body.notify is not None else body.game_count >= DEEP_FROM,
        ai_version=ai_version(body.look_ahead),
        seed=body.seed or random.SystemRandom().randrange(1, 2**31),
    )
    names_seen: dict[str, int] = {}
    for slot, d in enumerate(decks):
        name = d.name
        names_seen[name] = names_seen.get(name, 0) + 1
        if names_seen[name] > 1:
            name = f"{name} ({names_seen[name]})"
        run.decks.append(
            RunDeck(
                deck_version_id=d.versions[-1].id,
                slot=slot,
                name=name,
                archetype_override=(d.hints or {}).get("archetype"),
                hints=run_hints(d.hints),
            )
        )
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
        run.status = "cancelling"  # the worker kills the games in progress within a couple of seconds
    elif run.status not in ("cancelling", "cancelled"):
        raise HTTPException(409, f"the run is already {run.status}")
    db.commit()
    return run_out(run)


@router.get("/runs/{run_id}/activity")
def get_activity(run_id: int, db: DB, user: CurrentUser, cfg: Cfg) -> dict[str, Any]:
    """How long ago a game in progress last did something, for the cancel button: the web page waits a
    few seconds after a cancel press and asks the user to confirm if the games are still acting."""
    run = own_run(db, user, run_id)
    games = run_dir(cfg, run) / "games"
    last: float | None = None
    playing = 0
    for p in games.glob("*.live.jsonl") if games.is_dir() else []:
        try:
            mtime = p.stat().st_mtime  # each event is flushed as it happens
        except FileNotFoundError:  # the game finished as we looked
            continue
        playing += 1
        last = mtime if last is None else max(last, mtime)
    since = None if last is None else max(0.0, datetime.now(UTC).timestamp() - last)
    return {"status": run.status, "playing": playing, "seconds_since_action": since}


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: int, db: DB, user: CurrentUser, cfg: Cfg) -> None:
    """Delete a finished, cancelled or failed run with its games, stats and saved game logs."""
    run = own_run(db, user, run_id)
    if run.status in ("queued", "running", "cancelling"):
        raise HTTPException(409, "cancel the run before deleting it")
    folder = run_dir(cfg, run)
    # the child rows go explicitly too, so this doesn't depend on the database enforcing ON DELETE CASCADE
    # (SQLite doesn't unless asked)
    games = select(Game.id).where(Game.run_id == run.id).scalar_subquery()
    db.execute(delete(GamePlayer).where(GamePlayer.game_id.in_(games)))
    for model in (Game, CardGameStat, RunStats, ShareLink):
        db.execute(delete(model).where(model.run_id == run.id))
    db.execute(update(Notification).where(Notification.run_id == run.id).values(run_id=None))
    db.delete(run)
    db.commit()
    shutil.rmtree(folder, ignore_errors=True)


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


def _commanders(db: Session, run: Run, seat_order: list[int]) -> list[list[str]]:
    by_slot: dict[int, list[str]] = {}
    for rd in run.decks:
        v = db.get(DeckVersion, rd.deck_version_id)
        by_slot[rd.slot] = [str(c) for c in (v.snapshot.get("commanders", []) if v else [])]
    return [by_slot.get(slot, []) for slot in seat_order]


def _live_events(path: Path) -> tuple[list[int], list[dict[str, Any]]]:
    """A game in progress: its seat order and the events so far (a half-written last line is skipped)."""
    seat_order: list[int] = []
    events: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                break
            if e.get("type") == "game_info":
                seat_order = [int(x) for x in e.get("seat_order", [])]
            else:
                events.append(e)
    return seat_order, events


def run_dir(cfg: Settings, run: Run) -> Path:
    return cfg.storage_dir / "runs" / str(run.id)


def live_games(cfg: Settings, run: Run) -> dict[str, Any]:
    """Which games are being played right now, for the spectate page."""
    games = run_dir(cfg, run) / "games"
    playing = sorted(int(p.name.split(".")[0]) for p in games.glob("*.live.jsonl")) if games.is_dir() else []
    return {
        "status": run.status,
        "games": run.game_count,
        "games_done": run.games_done + run.games_failed,
        "playing": playing,
    }


def live_game(db: Session, cfg: Settings, run: Run, index: int, since: int, hands: bool) -> dict[str, Any]:
    """A game as it's played: the steps from ``since`` on. Once it ends, the rest of its replay."""
    g = db.scalar(select(Game).where(Game.run_id == run.id, Game.index == index))
    if g is not None:
        out = game_replay(db, run, index, hands)
        out["done"] = True
    else:
        path = live_path(run_dir(cfg, run), index)
        if index < 0 or index >= run.game_count:
            raise HTTPException(404, "no such game")
        seat_order, events = _live_events(path) if path.is_file() else ([], [])
        names_by_slot = {rd.slot: rd.name for rd in run.decks}
        out = {
            "index": index,
            "seats": [
                {"seat": i, "slot": slot, "name": names_by_slot.get(slot, f"deck {slot + 1}")}
                for i, slot in enumerate(seat_order)
            ],
            "winner_slot": None,
            "win_turn": None,
            "end_reason": "",
            "available": True,
            "done": False,
            "hands": hands,
            "turns": [],
            "cards": {},
            "steps": [],
        }
        if seat_order:
            names = [s["name"] for s in out["seats"]]
            commanders = _commanders(db, run, seat_order)
            out.update(replay(events, names, commanders, hands=hands, complete=False))
    out["total"] = len(out["steps"])
    out["steps"] = out["steps"][max(0, since) :]
    out["since"] = max(0, since)
    return out


def game_replay(db: Session, run: Run, index: int, hands: bool) -> dict[str, Any]:
    """The board at every step of one game. ``hands`` shows every hand, so only the run's owner gets it."""
    out = game_log(db, run, index)
    del out["turns"]
    g = db.scalar(select(Game).where(Game.run_id == run.id, Game.index == index))
    assert g is not None
    path = Path(g.log_uri) if g.log_uri else None
    if not out["available"] or path is None:
        return {**out, "turns": [], "cards": {}, "steps": [], "hands": False}
    names = [s["name"] for s in out["seats"]]
    commanders = _commanders(db, run, g.seat_order)
    out.update(replay(list(read_events(path)), names, commanders, hands=hands), hands=hands)
    return out


@router.get("/runs/{run_id}/games/{index}/replay")
def get_game_replay(
    run_id: int, index: int, db: DB, user: CurrentUser, hands: bool = False
) -> dict[str, Any]:
    return game_replay(db, own_run(db, user, run_id), index, hands)


@router.get("/runs/{run_id}/live")
def get_live(run_id: int, db: DB, user: CurrentUser, cfg: Cfg) -> dict[str, Any]:
    return live_games(cfg, own_run(db, user, run_id))


@router.get("/runs/{run_id}/games/{index}/live")
def get_live_game(
    run_id: int, index: int, db: DB, user: CurrentUser, cfg: Cfg, since: int = 0, hands: bool = False
) -> dict[str, Any]:
    return live_game(db, cfg, own_run(db, user, run_id), index, since, hands)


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


@router.get("/share/{token}/live")
def get_shared_live(token: str, db: DB, cfg: Cfg) -> dict[str, Any]:
    return live_games(cfg, shared_run(db, token))


@router.get("/share/{token}/games/{index}/live")
def get_shared_live_game(token: str, index: int, db: DB, cfg: Cfg, since: int = 0) -> dict[str, Any]:
    return live_game(db, cfg, shared_run(db, token), index, since, hands=False)


@router.get("/share/{token}/games/{index}/replay")
def get_shared_game_replay(token: str, index: int, db: DB) -> dict[str, Any]:
    # a share link never shows hands, whatever the query asks
    return game_replay(db, shared_run(db, token), index, hands=False)
