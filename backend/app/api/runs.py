"""Rules presets, runs (start, list, progress, cancel, delete), stats, games, replays and live games."""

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
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.decks import RulesIn, check_deck, deck_hints, own_deck, rules_from
from app.api.deps import DB, Cards, Cfg, CurrentUser
from app.config import Settings
from app.models import (
    CardGameStat,
    DeckVersion,
    Game,
    GamePlayer,
    Run,
    RunDeck,
    RunStats,
    User,
)
from app.models.base import utcnow
from app.runs.batch import ai_version, ended_path, live_path, uses_flat_mc
from app.runs.playlog import public_log, read_events
from app.runs.replay import replay
from app.runs.rules import preset
from app.runs.store import build_report, deck_from_snapshot

router = APIRouter(tags=["runs"])

RUN_SIZES = (10, 100, 1000)
DEEP_FROM = 1000
MAX_GAMES = 100_000
MAX_MINUTES = 7 * 24 * 60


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
        "max_games": MAX_GAMES,
        "max_minutes": MAX_MINUTES,
    }


class RunIn(BaseModel):
    deck_ids: list[int]
    rules: RulesIn = RulesIn()
    game_count: int | None = None  # this many games, or
    time_limit_minutes: int | None = None  # as many games as fit in this time
    mode: str = "batch"
    seed: int | None = Field(default=None, ge=1, lt=2**31)
    notify: bool | None = None
    look_ahead: bool = False  # Forge's Monte Carlo look-ahead: fewer blunders, slower games
    force: bool = False  # start even if decks have validation errors


def run_hints(hints: dict[str, Any] | None) -> dict[str, Any] | None:
    """The themes, card tags and combos a run passes to the engine, or None when the deck has none."""
    h = deck_hints(hints)
    return h if h["themes"] or h["cards"] or h["combos"] else None


def time_used(run: Run, now: datetime | None = None) -> int:
    """Seconds a run has spent playing: up to its last saved game, plus the time since while it plays."""
    used = run.time_used_s or 0
    if run.status != "running" or run.heartbeat_at is None:
        return used
    beat = run.heartbeat_at if run.heartbeat_at.tzinfo else run.heartbeat_at.replace(tzinfo=UTC)
    return used + max(0, int(((now or utcnow()) - beat).total_seconds()))


def games_per_hour(run: Run, now: datetime | None = None) -> float | None:
    """Games finished per hour since the run started (to its end, or now while it plays): the number to
    compare settings such as games at once by, as one game's time grows with more playing together. None
    until a game has finished and a minute has passed."""
    if run.started_at is None or run.games_done <= 0:
        return None
    start = run.started_at if run.started_at.tzinfo else run.started_at.replace(tzinfo=UTC)
    end = run.finished_at or now or utcnow()
    end = end if end.tzinfo else end.replace(tzinfo=UTC)
    seconds = (end - start).total_seconds()
    if run.time_limit_s is not None:  # its clock leaves out the time the app was closed
        seconds = time_used(run, now)
    if seconds < 60:
        return None
    return round(run.games_done * 3600 / seconds, 1)


def run_out(run: Run) -> dict[str, Any]:
    return {
        "id": run.id,
        "status": run.status,
        "format": run.format,
        "mode": run.mode,
        "game_count": run.game_count,
        "time_limit_s": run.time_limit_s,
        "time_used_s": time_used(run),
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
        "games_per_hour": games_per_hour(run),
    }


@router.post("/runs", status_code=201)
def start_run(body: RunIn, request: Request, db: DB, user: CurrentUser, cards: Cards) -> dict[str, Any]:
    if body.mode not in ("batch", "spectate"):
        raise HTTPException(422, "play mode arrives in a later phase; use mode 'batch' or 'spectate'")
    if body.mode == "spectate" and body.game_count != 1:
        raise HTTPException(422, "a spectate run plays one game")
    if (body.game_count is None) == (body.time_limit_minutes is None):
        raise HTTPException(422, "give either a number of games or a time limit")
    if body.game_count is not None and not 1 <= body.game_count <= MAX_GAMES:
        raise HTTPException(422, f"the number of games must be from 1 to {MAX_GAMES:,}")
    if body.time_limit_minutes is not None and not 1 <= body.time_limit_minutes <= MAX_MINUTES:
        raise HTTPException(422, f"the time limit must be from 1 minute to {MAX_MINUTES // (24 * 60)} days")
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
    run = Run(
        user_id=user.id,
        format=fmt,
        rules=rules.to_json(),
        game_count=body.game_count or 0,
        time_limit_s=body.time_limit_minutes * 60 if body.time_limit_minutes is not None else None,
        mode=body.mode,
        status="queued",
        notify=body.notify
        if body.notify is not None
        else (body.game_count or 0) >= DEEP_FROM or (body.time_limit_minutes or 0) >= 60,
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
        run.error = "the run couldn't be queued; restart the app and try again"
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
    for model in (Game, CardGameStat, RunStats):
        db.execute(delete(model).where(model.run_id == run.id))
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
        if not path.is_file():  # the game just ended and is being saved
            path = ended_path(path)
        # a timed run's number of games isn't known (0) until it ends
        if index < 0 or 0 < run.game_count <= index:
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
