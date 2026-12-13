"""SQLAlchemy base and engine helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(UTC)


def database_url() -> str:
    from app.config import settings

    return settings().database_url


def make_engine(url: str | None = None) -> Engine:
    """An engine for ``url`` (default: the app's database). SQLite gets the settings a web server and a
    background job thread need to share one file: write-ahead logging, a busy timeout and foreign keys."""
    url = url or database_url()
    u = make_url(url)
    if u.get_backend_name() != "sqlite":
        return create_engine(url, future=True, pool_pre_ping=True)
    if u.database and u.database != ":memory:":
        Path(u.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, future=True, connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn: Any, _record: Any) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=30000")
        if u.database and u.database != ":memory:":
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return engine
