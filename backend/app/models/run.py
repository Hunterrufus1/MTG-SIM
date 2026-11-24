"""Runs, their games and stats, share links, and notification records.

``Game.result`` keeps the bridge's whole result (the normalised columns are for queries), and
``Game.cards`` / ``Game.blunders`` keep the per-game card usage and blunder counts, so a report can be
rebuilt from the database at any time. Full event logs live in storage (``log_uri``).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow

RUN_STATUSES = ("queued", "running", "cancelling", "cancelled", "finished", "failed")


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    format: Mapped[str] = mapped_column(String(8))
    rules: Mapped[dict[str, Any]] = mapped_column(JSON)
    game_count: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(12), default="batch")
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)
    notify: Mapped[bool] = mapped_column(default=False)
    games_done: Mapped[int] = mapped_column(Integer, default=0)
    games_failed: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    seat_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_version: Mapped[str] = mapped_column(String(40))
    engine_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    seed: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # updated after every game; a "running" run whose heartbeat goes quiet lost its worker
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    decks: Mapped[list[RunDeck]] = relationship(cascade="all, delete-orphan", order_by="RunDeck.slot")


class RunDeck(Base):
    __tablename__ = "run_decks"
    __table_args__ = (UniqueConstraint("run_id", "slot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    deck_version_id: Mapped[int] = mapped_column(ForeignKey("deck_versions.id"))
    slot: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200))  # deck name at run time, for reports
    # the deck type its owner set (deck hints), passed to Forge; None lets Forge work it out
    archetype_override: Mapped[str | None] = mapped_column(String(12), nullable=True)
    # themes and card tags its owner set (deck hints) when the run started; None when there were none
    hints: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # Forge's read of the deck in this run: {archetype, strategies, combos, forced}, from the first game
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class Game(Base):
    __tablename__ = "games"
    __table_args__ = (UniqueConstraint("run_id", "index"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    index: Mapped[int] = mapped_column(Integer)
    seed: Mapped[str] = mapped_column(String(24))  # signed 64-bit; kept as text for portability
    seat_order: Mapped[list[int]] = mapped_column(JSON)
    winner_slot: Mapped[int | None] = mapped_column(Integer, nullable=True)
    win_turn: Mapped[int | None] = mapped_column(Integer, nullable=True)  # round of the win
    win_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    end_reason: Mapped[str] = mapped_column(String(20))
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    log_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    cards: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    blunders: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    players: Mapped[list[GamePlayer]] = relationship(cascade="all, delete-orphan", order_by="GamePlayer.seat")


class GamePlayer(Base):
    __tablename__ = "game_players"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), index=True)
    slot: Mapped[int] = mapped_column(Integer)
    seat: Mapped[int] = mapped_column(Integer)
    mulligans: Mapped[int] = mapped_column(Integer, default=0)
    elimination_turn: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eliminated_by_slot: Mapped[int | None] = mapped_column(Integer, nullable=True)
    elimination_cause: Mapped[str | None] = mapped_column(String(40), nullable=True)
    damage_dealt: Mapped[int] = mapped_column(Integer, default=0)
    commander_casts: Mapped[int] = mapped_column(Integer, default=0)
    final_life: Mapped[int] = mapped_column(Integer, default=0)


class CardGameStat(Base):
    __tablename__ = "card_game_stats"
    __table_args__ = (UniqueConstraint("run_id", "deck_slot", "card_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    deck_slot: Mapped[int] = mapped_column(Integer)
    card_name: Mapped[str] = mapped_column(Text)
    card_oracle_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    games_drawn: Mapped[int] = mapped_column(Integer)
    games_cast: Mapped[int] = mapped_column(Integer)
    wins_when_drawn: Mapped[int] = mapped_column(Integer)
    wins_when_cast: Mapped[int] = mapped_column(Integer)


class RunStats(Base):
    __tablename__ = "run_stats"

    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    stats: Mapped[dict[str, Any]] = mapped_column(JSON)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ShareLink(Base):
    __tablename__ = "share_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(Text)
    auth: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), nullable=True)
    channel: Mapped[str] = mapped_column(String(10))  # email | push
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
