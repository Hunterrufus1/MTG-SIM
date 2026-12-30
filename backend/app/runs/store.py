"""Read and write runs in the database: saving games as they finish, and building reports from them."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.decks.parser import DeckLine, ParsedDeck
from app.models import CardGameStat, DeckVersion, Game, GamePlayer, Run, RunStats
from app.models.base import utcnow
from app.runs.batch import GameRecord
from app.runs.report import blunders_from_json, blunders_to_json, full_report, usage_from_json, usage_to_json
from app.stats.cards import CardRow
from app.stats.model import summarize


def deck_from_snapshot(snap: dict[str, Any]) -> ParsedDeck:
    return ParsedDeck(
        name=str(snap.get("name", "Deck")),
        commanders=[str(c) for c in snap.get("commanders", [])],
        cards=[DeckLine(str(c["name"]), int(c["qty"]), i + 1) for i, c in enumerate(snap.get("cards", []))],
    )


def run_decks(session: Session, run: Run) -> list[ParsedDeck]:
    out = []
    for rd in run.decks:
        dv = session.get(DeckVersion, rd.deck_version_id)
        if dv is None:
            raise LookupError(f"deck version {rd.deck_version_id} is gone")
        d = deck_from_snapshot(dv.snapshot)
        d.name = rd.name
        d.archetype = rd.archetype_override
        d.hints = rd.hints
        out.append(d)
    return out


def note_plans(run: Run, rec: GameRecord) -> None:
    """Keep Forge's read of each deck (from the game's deck_plan events) on the run's decks, once."""
    by_slot = {rd.slot: rd for rd in run.decks}
    for seat, plan in rec.plans.items():
        if seat >= len(rec.seat_order):
            continue
        rd = by_slot.get(rec.seat_order[seat])
        if rd is not None and rd.plan is None:
            rd.plan = plan


def save_game(session: Session, run: Run, rec: GameRecord) -> Game:
    log_uri = str(rec.log_path) if rec.log_path else None
    if rec.result is None:
        g = Game(
            run_id=run.id,
            index=rec.index,
            seed=str(rec.seed),
            seat_order=rec.seat_order,
            end_reason="error",
            error=rec.error,
            log_uri=log_uri,
        )
        session.add(g)
        run.games_failed += 1
        return g
    note_plans(run, rec)
    s = summarize(rec.index, rec.result)
    g = Game(
        run_id=run.id,
        index=rec.index,
        seed=str(rec.seed),
        seat_order=rec.seat_order,
        winner_slot=s.winner_slot,
        win_turn=s.win_round,
        win_type=s.win_type,
        end_reason=s.end_reason,
        duration_ms=s.duration_ms,
        # a game the engine stopped on an error mid-game still has a result; keep its error findable
        error=rec.result.get("error") or rec.error,
        log_uri=log_uri,
        result=rec.result,
        cards=usage_to_json(rec.cards) if rec.cards else None,
        blunders=blunders_to_json(rec.blunders) if rec.blunders else None,
    )
    for p in s.players:
        g.players.append(
            GamePlayer(
                slot=p.slot,
                seat=p.seat,
                mulligans=p.mulligans,
                elimination_turn=p.elimination_round,
                eliminated_by_slot=p.eliminated_by_slot,
                elimination_cause=p.elimination_cause,
                damage_dealt=p.damage_dealt,
                commander_casts=p.commander_casts,
                final_life=p.final_life,
            )
        )
    session.add(g)
    run.games_done += 1
    return g


def build_report(session: Session, run: Run, with_cards: bool) -> tuple[dict[str, Any], list[list[CardRow]]]:
    """The report from the games saved so far (a partial report while the run is going)."""
    rows = session.scalars(
        select(Game).where(Game.run_id == run.id, Game.result.is_not(None)).order_by(Game.index)
    ).all()
    games = [summarize(g.index, {**(g.result or {}), "seat_order": g.seat_order}) for g in rows]
    blunders = [(g.seat_order, blunders_from_json(g.blunders)) for g in rows if g.blunders]
    usage = [(s, usage_from_json(g.cards)) for s, g in zip(games, rows, strict=True) if g.cards]
    names = [rd.name for rd in run.decks]
    combos = [list((rd.hints or {}).get("combos", [])) for rd in run.decks]
    rep, card_rows = full_report(games, names, run.seat_note, blunders, usage, with_cards, combos)
    rep["games_planned"] = run.game_count or None  # None: a timed run that's still playing
    rep["games_failed"] = run.games_failed
    rep["partial"] = run.status not in ("finished", "cancelled", "failed")
    rep["rules"] = run.rules
    rep["ai_version"] = run.ai_version
    rep["engine_version"] = run.engine_version
    return rep, card_rows


def save_final_stats(session: Session, run: Run) -> dict[str, Any]:
    rep, card_rows = build_report(session, run, with_cards=True)
    rep["partial"] = False
    existing = session.get(RunStats, run.id)
    if existing:
        existing.stats = rep
        existing.computed_at = utcnow()
    else:
        session.add(RunStats(run_id=run.id, stats=rep))
    for slot, deck_rows in enumerate(card_rows):
        for r in deck_rows:
            session.add(
                CardGameStat(
                    run_id=run.id,
                    deck_slot=slot,
                    card_name=r.card,
                    games_drawn=r.games_drawn,
                    games_cast=r.games_cast,
                    wins_when_drawn=r.wins_when_drawn,
                    wins_when_cast=r.rate_cast.successes,
                )
            )
    return rep
