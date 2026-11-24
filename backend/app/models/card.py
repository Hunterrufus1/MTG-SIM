"""Card data synced from Scryfall's oracle cards (one row per oracle card)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Card(Base):
    __tablename__ = "cards"

    oracle_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    scryfall_id: Mapped[str] = mapped_column(String(36))
    name: Mapped[str] = mapped_column(Text, index=True)
    # lower-cased front-face name, for lookups of "Name" when the card is "Name // Other"
    lookup_name: Mapped[str] = mapped_column(Text, index=True)
    color_identity: Mapped[list[str]] = mapped_column(JSON)
    type_line: Mapped[str] = mapped_column(Text)
    cmc: Mapped[float] = mapped_column(Float)
    legalities: Mapped[dict[str, str]] = mapped_column(JSON)
    image_uris: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class CardAlias(Base):
    """Another printed name for an oracle card: Secret Lair and Universes Within printings that rename
    a card (Scryfall's ``flavor_name``). Deck names are rewritten to the oracle name before Forge sees
    them, because Forge only knows oracle names."""

    __tablename__ = "card_aliases"

    alias_key: Mapped[str] = mapped_column(Text, primary_key=True)  # lower-cased alias
    alias: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)  # the oracle name
