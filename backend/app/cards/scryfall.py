"""Sync Scryfall's oracle-cards bulk file into the cards table, and look cards up.

Scryfall asks clients to use bulk data rather than per-card API calls, and to send a User-Agent
and Accept header: https://scryfall.com/docs/api
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import Base, Card

BULK_INDEX = "https://api.scryfall.com/bulk-data"
HEADERS = {"User-Agent": "mtg-sim/0.1", "Accept": "application/json"}
# Not real cards for deck-building purposes.
_SKIP_LAYOUTS = {"token", "double_faced_token", "emblem", "art_series", "vanguard", "scheme", "planar"}


def download_oracle_cards(dest: Path, client: httpx.Client | None = None) -> Path:
    """Download the current oracle-cards bulk file to ``dest`` and return its path."""
    own = client is None
    client = client or httpx.Client(headers=HEADERS, timeout=120, follow_redirects=True)
    try:
        index = client.get(BULK_INDEX).raise_for_status().json()
        entry = next(d for d in index["data"] if d["type"] == "oracle_cards")
        with client.stream("GET", entry["download_uri"]) as r:
            r.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
        return dest
    finally:
        if own:
            client.close()


def front_name(name: str) -> str:
    return name.split(" // ")[0]


def to_row(card: dict[str, Any]) -> dict[str, Any] | None:
    """Map one Scryfall card object to a cards row, or None for objects that aren't deck cards."""
    if card.get("layout") in _SKIP_LAYOUTS or "oracle_id" not in card:
        return None
    faces = card.get("card_faces") or []
    image_uris = card.get("image_uris") or (faces[0].get("image_uris") if faces else None)
    type_line = card.get("type_line") or " // ".join(f.get("type_line", "") for f in faces)
    return {
        "oracle_id": card["oracle_id"],
        "scryfall_id": card["id"],
        "name": card["name"],
        "lookup_name": front_name(card["name"]).lower(),
        "color_identity": list(card.get("color_identity", [])),
        "type_line": type_line,
        "cmc": float(card.get("cmc", 0.0)),
        "legalities": dict(card.get("legalities", {})),
        "image_uris": image_uris,
    }


def iter_rows(cards: Iterable[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for c in cards:
        row = to_row(c)
        if row is not None:
            yield row


def sync_cards(engine: Engine, bulk_file: Path, batch_size: int = 2000) -> int:
    """Upsert every card in a bulk file. Returns the number of rows written."""
    Base.metadata.create_all(engine, tables=[Card.__table__])  # type: ignore[list-item]
    cards = json.loads(bulk_file.read_text(encoding="utf-8"))
    rows = list(iter_rows(cards))
    with Session(engine) as session:
        if engine.dialect.name == "postgresql":
            for i in range(0, len(rows), batch_size):
                stmt = pg_insert(Card).values(rows[i : i + batch_size])
                update = {c: stmt.excluded[c] for c in rows[0] if c != "oracle_id"}
                session.execute(stmt.on_conflict_do_update(index_elements=["oracle_id"], set_=update))
        else:
            for row in rows:
                session.merge(Card(**row))
        session.commit()
    return len(rows)


@dataclass(frozen=True)
class CardInfo:
    name: str
    color_identity: frozenset[str]
    type_line: str
    legalities: tuple[tuple[str, str], ...] = ()

    def legality(self, fmt: str) -> str | None:
        return dict(self.legalities).get(fmt)


class CardIndex:
    """Name lookup over the synced cards (case-insensitive, front-face names accepted)."""

    def __init__(self, cards: Iterable[CardInfo]):
        self._by_name: dict[str, CardInfo] = {}
        for c in cards:
            self._by_name[c.name.lower()] = c
            self._by_name.setdefault(front_name(c.name).lower(), c)

    @classmethod
    def from_engine(cls, engine: Engine) -> CardIndex:
        with Session(engine) as s:
            rows = s.execute(select(Card.name, Card.color_identity, Card.type_line, Card.legalities)).all()
        return cls(
            CardInfo(n, frozenset(ci), t, tuple(sorted((leg or {}).items()))) for n, ci, t, leg in rows
        )

    @classmethod
    def from_scryfall_json(cls, cards: Iterable[dict[str, Any]]) -> CardIndex:
        return cls(
            CardInfo(
                r["name"],
                frozenset(r["color_identity"]),
                r["type_line"],
                tuple(sorted(r["legalities"].items())),
            )
            for r in iter_rows(cards)
        )

    def get(self, name: str) -> CardInfo | None:
        return self._by_name.get(name.lower())

    def __len__(self) -> int:
        return len({id(v) for v in self._by_name.values()})
