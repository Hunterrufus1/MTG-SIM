"""Saved decks, their versions, and pods (a set of 2 or 4 deck versions).

Runs point at deck versions, so editing a deck never changes an old report. ``DeckVersion.snapshot`` is
the parsed deck (``name``, ``commanders``, ``cards`` [{name, qty}]), the same shape the bridge takes.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow


class Deck(Base):
    __tablename__ = "decks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    commanders: Mapped[list[str]] = mapped_column(JSON, default=list)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    archetype: Mapped[str | None] = mapped_column(String(40), nullable=True)
    archetype_override: Mapped[str | None] = mapped_column(String(40), nullable=True)
    hints: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # set when a deck with runs is deleted: it leaves the deck list, its versions stay for the runs' reports
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    cards: Mapped[list[DeckCard]] = relationship(cascade="all, delete-orphan", order_by="DeckCard.id")
    versions: Mapped[list[DeckVersion]] = relationship(
        cascade="all, delete-orphan", order_by="DeckVersion.id", back_populates="deck"
    )


class DeckCard(Base):
    __tablename__ = "deck_cards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    deck_id: Mapped[int] = mapped_column(ForeignKey("decks.id", ondelete="CASCADE"), index=True)
    card_name: Mapped[str] = mapped_column(Text)
    # filled when the card database knows the name
    card_oracle_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer)


class DeckVersion(Base):
    __tablename__ = "deck_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    deck_id: Mapped[int] = mapped_column(ForeignKey("decks.id", ondelete="CASCADE"), index=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    deck: Mapped[Deck] = relationship(back_populates="versions")


class Pod(Base):
    __tablename__ = "pods"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    format: Mapped[str] = mapped_column(String(8))  # 4p | 1v1
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    decks: Mapped[list[PodDeck]] = relationship(cascade="all, delete-orphan", order_by="PodDeck.slot")


class PodDeck(Base):
    __tablename__ = "pod_decks"
    __table_args__ = (UniqueConstraint("pod_id", "slot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pod_id: Mapped[int] = mapped_column(ForeignKey("pods.id", ondelete="CASCADE"), index=True)
    deck_version_id: Mapped[int] = mapped_column(ForeignKey("deck_versions.id"))
    slot: Mapped[int] = mapped_column(Integer)
