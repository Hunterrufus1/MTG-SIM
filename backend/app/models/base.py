"""SQLAlchemy base and engine helpers."""

from __future__ import annotations

import os
from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(UTC)


def database_url() -> str:
    return os.environ.get("MTGSIM_DATABASE_URL", "postgresql+psycopg://mtgsim:mtgsim@localhost:5432/mtgsim")


def make_engine(url: str | None = None) -> Engine:
    return create_engine(url or database_url(), future=True)
