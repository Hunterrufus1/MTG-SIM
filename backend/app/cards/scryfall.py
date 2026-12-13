"""Sync Scryfall's oracle-cards bulk file into the cards table, and look cards up.

Printings that rename a card (Secret Lair, Universes Within: Scryfall's ``flavor_name``) aren't in the
oracle-cards file, which holds one printing per card. Their names come from the unique-artwork file
and go into ``card_aliases``, so a decklist that uses them resolves to the oracle card.

Scryfall asks clients to use bulk data rather than per-card API calls, and to send a User-Agent
and Accept header: https://scryfall.com/docs/api
"""

from __future__ import annotations

import gzip
import io
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import Base, Card, CardAlias

BULK_INDEX = "https://api.scryfall.com/bulk-data"
ORACLE_CARDS = "https://api.scryfall.com/bulk-data/oracle-cards"
UNIQUE_ARTWORK = "https://api.scryfall.com/bulk-data/unique-artwork"
HEADERS = {"User-Agent": "mtg-sim/0.2", "Accept": "application/json;q=0.9,*/*;q=0.8"}
# Not real cards for deck-building purposes.
_SKIP_LAYOUTS = {"token", "double_faced_token", "emblem", "art_series", "vanguard", "scheme", "planar"}


class ScryfallError(RuntimeError):
    pass


def _get_json(client: httpx.Client, url: str) -> Any:
    r = client.get(url)
    if r.is_error:
        raise ScryfallError(f"Scryfall {url} returned HTTP {r.status_code}: {r.text[:300]}")
    try:
        return r.json()
    except ValueError as e:
        raise ScryfallError(f"Scryfall {url} didn't return JSON: {r.text[:300]}") from e


def _download_link(obj: Any) -> str | None:
    if not isinstance(obj, dict):
        return None
    # Scryfall switched oracle-cards to JSON Lines (``jsonl_download_uri``); older responses had
    # ``download_uri`` with one JSON array. read_cards() takes either, but streams JSON Lines a card at
    # a time, which matters for the larger unique-artwork file, so that's preferred.
    link = obj.get("jsonl_download_uri") or obj.get("download_uri") or obj.get("download_url")
    return link if isinstance(link, str) else None


def oracle_cards_link(client: httpx.Client, kind: str = "oracle_cards") -> str:
    """The URL of today's bulk file of this ``kind`` (``oracle_cards`` or ``unique_artwork``). It
    changes daily, so it's looked up each time.

    Asks for the bulk object directly, then falls back to the bulk-data list and to the entry's own
    ``uri``, so a change in where Scryfall puts the link doesn't break the sync."""
    direct = ORACLE_CARDS if kind == "oracle_cards" else UNIQUE_ARTWORK
    tried: list[str] = []
    try:
        obj = _get_json(client, direct)
        if link := _download_link(obj):
            return link
        tried.append(f"{direct} keys {sorted(obj) if isinstance(obj, dict) else type(obj).__name__}")
    except ScryfallError as e:
        tried.append(str(e))
    index = _get_json(client, BULK_INDEX)
    entries = index.get("data", []) if isinstance(index, dict) else []
    entry = next((d for d in entries if isinstance(d, dict) and d.get("type") == kind), None)
    if entry is None:
        keys = sorted(index) if isinstance(index, dict) else type(index).__name__
        raise ScryfallError(f"no {kind} entry in the bulk-data list (keys {keys}); tried {tried}")
    if link := _download_link(entry):
        return link
    uri = entry.get("uri")
    if isinstance(uri, str) and (link := _download_link(_get_json(client, uri))):
        return link
    raise ScryfallError(f"no download link for {kind} (entry keys {sorted(entry)}); tried {tried}")


def download_oracle_cards(dest: Path, client: httpx.Client | None = None, kind: str = "oracle_cards") -> Path:
    """Download the current bulk file of this ``kind`` to ``dest`` and return its path."""
    own = client is None
    client = client or httpx.Client(headers=HEADERS, timeout=120, follow_redirects=True)
    try:
        link = oracle_cards_link(client, kind)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        with client.stream("GET", link) as r:
            if r.is_error:
                raise ScryfallError(f"downloading {link} returned HTTP {r.status_code}")
            with tmp.open("wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
        tmp.replace(dest)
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


def read_cards(path: Path) -> Iterator[dict[str, Any]]:
    """Card objects from a bulk file: a JSON array or JSON Lines, either one optionally gzipped."""
    with path.open("rb") as raw:
        gz = raw.read(2) == b"\x1f\x8b"
    opener = gzip.open if gz else open
    with opener(path, "rb") as f:
        text = io.TextIOWrapper(f, encoding="utf-8")
        first = ""
        while not first:
            ch = text.read(1)
            if not ch:
                return
            first = ch.strip()
        if first == "[":
            cards = json.loads(first + text.read())
            yield from (c for c in cards if isinstance(c, dict))
            return
        line = first + text.readline()
        lineno = 1
        while True:
            line = line.strip().rstrip(",")
            if line and line not in ("[", "]"):
                try:
                    obj = json.loads(line)
                except ValueError as e:
                    raise ValueError(f"{path}: line {lineno} isn't JSON: {line[:80]}") from e
                if isinstance(obj, dict):
                    yield obj
            line = text.readline()
            if not line:
                return
            lineno += 1


def iter_rows(cards: Iterable[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for c in cards:
        row = to_row(c)
        if row is not None:
            yield row


def sync_cards(engine: Engine, bulk_file: Path, batch_size: int = 2000) -> int:
    """Upsert every card in a bulk file. Returns the number of rows written."""
    Base.metadata.create_all(engine, tables=[Card.__table__])  # type: ignore[list-item]
    rows = list(iter_rows(read_cards(bulk_file)))
    with Session(engine) as session:
        if engine.dialect.name in ("postgresql", "sqlite") and rows:
            insert = pg_insert if engine.dialect.name == "postgresql" else sqlite_insert
            # SQLite allows at most 32,766 bound values in one statement
            step = batch_size if engine.dialect.name == "postgresql" else max(1, 30000 // len(rows[0]))
            for i in range(0, len(rows), step):
                stmt = insert(Card).values(rows[i : i + step])
                update = {c: stmt.excluded[c] for c in rows[0] if c != "oracle_id"}
                session.execute(stmt.on_conflict_do_update(index_elements=["oracle_id"], set_=update))
        else:
            for row in rows:
                session.merge(Card(**row))
        session.commit()
    return len(rows)


def alias_rows(cards: Iterable[dict[str, Any]]) -> dict[str, tuple[str, str]]:
    """``{alias lower-cased: (alias, oracle name)}`` from every printing's ``flavor_name`` (and a face's,
    which maps to the whole card). Names that are already some card's oracle name are left out."""
    out: dict[str, tuple[str, str]] = {}
    oracle_names: set[str] = set()
    for c in cards:
        if c.get("layout") in _SKIP_LAYOUTS or "oracle_id" not in c or "name" not in c:
            continue
        name = str(c["name"])
        oracle_names.add(name.lower())
        oracle_names.add(front_name(name).lower())
        alts = [c.get("flavor_name")] + [f.get("flavor_name") for f in c.get("card_faces") or []]
        for alt in alts:
            if isinstance(alt, str) and alt.strip():
                out.setdefault(alt.strip().lower(), (alt.strip(), name))
    return {k: v for k, v in out.items() if k not in oracle_names}


def sync_aliases(engine: Engine, bulk_file: Path) -> int:
    """Replace the alias table with the alternate names in a bulk file (unique-artwork or default-cards).
    Returns the number of aliases."""
    Base.metadata.create_all(engine, tables=[CardAlias.__table__])  # type: ignore[list-item]
    aliases = alias_rows(read_cards(bulk_file))
    with Session(engine) as session:
        known = {n.lower() for (n,) in session.execute(select(Card.name))}
        known |= {n for (n,) in session.execute(select(Card.lookup_name))}
        session.query(CardAlias).delete()
        session.add_all(
            CardAlias(alias_key=k, alias=a, name=n) for k, (a, n) in aliases.items() if k not in known
        )
        session.commit()
        return session.query(CardAlias).count()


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

    def __init__(self, cards: Iterable[CardInfo], aliases: dict[str, str] | None = None):
        self._by_name: dict[str, CardInfo] = {}
        for c in cards:
            self._by_name[c.name.lower()] = c
            self._by_name.setdefault(front_name(c.name).lower(), c)
        # alias (lower-cased) -> oracle name, only for oracle names we know
        self._aliases = {
            k.lower(): v
            for k, v in (aliases or {}).items()
            if k.lower() not in self._by_name and v.lower() in self._by_name
        }

    @classmethod
    def from_engine(cls, engine: Engine) -> CardIndex:
        with Session(engine) as s:
            rows = s.execute(select(Card.name, Card.color_identity, Card.type_line, Card.legalities)).all()
            try:
                aliases = {a: n for a, n in s.execute(select(CardAlias.alias_key, CardAlias.name))}
            except DBAPIError:  # the alias table is missing until migration 0004 runs
                s.rollback()
                aliases = {}
        return cls(
            (CardInfo(n, frozenset(ci), t, tuple(sorted((leg or {}).items()))) for n, ci, t, leg in rows),
            aliases,
        )

    @classmethod
    def from_scryfall_json(cls, cards: Iterable[dict[str, Any]]) -> CardIndex:
        cards = list(cards)
        return cls(
            (
                CardInfo(
                    r["name"],
                    frozenset(r["color_identity"]),
                    r["type_line"],
                    tuple(sorted(r["legalities"].items())),
                )
                for r in iter_rows(cards)
            ),
            {k: n for k, (_, n) in alias_rows(cards).items()},
        )

    def get(self, name: str) -> CardInfo | None:
        """The card with this oracle name (or front-face name). Alternate printed names don't count:
        resolve them with ``canonical`` first, because Forge only knows oracle names."""
        return self._by_name.get(name.lower())

    def alias_of(self, name: str) -> str | None:
        """The oracle name for an alternate printed name (e.g. a Secret Lair rename), else None."""
        return self._aliases.get(name.lower())

    def canonical(self, name: str) -> str | None:
        """The name to give Forge: the name itself when it's a known card, the oracle name when it's an
        alternate printed name, None when it's unknown."""
        if self.get(name) is not None:
            return name
        return self.alias_of(name)

    def __len__(self) -> int:
        return len({id(v) for v in self._by_name.values()})
