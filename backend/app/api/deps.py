"""Shared FastAPI dependencies: database session, settings, the signed-in user."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cards.scryfall import CardIndex
from app.config import Settings
from app.models import User, UserSession
from app.models.base import utcnow

SESSION_COOKIE = "mtgsim_session"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def get_settings(request: Request) -> Settings:
    cfg: Settings = request.app.state.settings
    return cfg


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as s:
        yield s


DB = Annotated[Session, Depends(get_db)]
Cfg = Annotated[Settings, Depends(get_settings)]


def optional_user(db: DB, mtgsim_session: Annotated[str | None, Cookie()] = None) -> User | None:
    if not mtgsim_session:
        return None
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(mtgsim_session)))
    if sess is None:
        return None
    expires = sess.expires_at if sess.expires_at.tzinfo else sess.expires_at.replace(tzinfo=utcnow().tzinfo)
    if expires < utcnow():
        return None
    return db.get(User, sess.user_id)


def current_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if user is None:
        raise HTTPException(401, "sign in first")
    return user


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
