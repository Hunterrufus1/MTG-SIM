"""Database engine and sessions for the app and its job thread."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.base import make_engine


@lru_cache(maxsize=1)
def engine() -> Engine:
    return make_engine()


@lru_cache(maxsize=1)
def session_factory() -> sessionmaker[Session]:
    return sessionmaker(engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    with session_factory()() as s:
        yield s
