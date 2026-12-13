"""Shared FastAPI dependencies: database session, settings, the local user."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.cards.scryfall import CardIndex
from app.config import Settings
from app.models import User

LOCAL_EMAIL = "local"


def get_settings(request: Request) -> Settings:
    cfg: Settings = request.app.state.settings
    return cfg


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as s:
        yield s


DB = Annotated[Session, Depends(get_db)]
Cfg = Annotated[Settings, Depends(get_settings)]


def local_user(db: Session) -> User:
    """The app's one user, created on first use. Everything a user saves belongs to it, so the
    ``own_*`` checks in the routes keep working unchanged."""
    user = db.scalar(select(User).where(User.email == LOCAL_EMAIL))
    if user is None:
        user = User(email=LOCAL_EMAIL, auth_provider="local")
        db.add(user)
        try:
            db.commit()
        except IntegrityError:  # another request created it first
            db.rollback()
            user = db.scalars(select(User).where(User.email == LOCAL_EMAIL)).one()
    return user


def current_user(db: DB) -> User:
    return local_user(db)


CurrentUser = Annotated[User, Depends(current_user)]


class CardIndexCache:
    """The card database as a name index, reloaded at most every ``ttl`` seconds."""

    def __init__(self, ttl: float = 3600):
        self.ttl = ttl
        self._index: CardIndex | None = None
        self._loaded = 0.0
        self._lock = threading.Lock()

    def get(self, db: Session) -> CardIndex | None:
        with self._lock:
            if self._index is None or time.monotonic() - self._loaded > self.ttl:
                idx = CardIndex.from_engine(db.get_bind())  # type: ignore[arg-type]
                self._index = idx if len(idx) else None
                self._loaded = time.monotonic()
            return self._index

    def set(self, index: CardIndex | None) -> None:
        with self._lock:
            self._index = index
            self._loaded = time.monotonic() if index is not None else 0.0


def card_index(request: Request, db: DB) -> CardIndex | None:
    cache: CardIndexCache = request.app.state.card_index
    return cache.get(db)


Cards = Annotated[CardIndex | None, Depends(card_index)]


def http_client(request: Request) -> Any:
    return request.app.state.http
