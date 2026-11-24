from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.main import create_app
from app.config import Settings
from app.models import Base
from app.notify.email import read_outbox


class GamePool:
    """Stands in for BridgePool. The deck in seat ``winner_seat`` wins on round 5 and knocks out the rest."""

    engine_version = "fake-engine"

    def __init__(self, winner_seat: int = 0, on_game: Callable[[int], None] | None = None) -> None:
        self.winner_seat = winner_seat
        self.on_game = on_game
        self.played = 0
        self.requests: list[dict[str, Any]] = []
        self.aborted = False

    def abort(self) -> None:
        self.aborted = True

    def map_games(
        self, requests: Iterable[dict[str, Any]], on_event: Callable[[dict[str, Any]], Any] | None = None
    ) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
        for req in requests:
            self.requests.append(req)
            sink = on_event(req) if on_event else None
            order = req["seat_order"]
            n = len(order)
            w = self.winner_seat
            if sink:
                for seat in range(n):
                    deck = req["decks"][order[seat]]
                    sink(
                        {
                            "type": "deck_plan",
                            "seat": seat,
                            "archetype": deck.get("archetype", "midrange"),
                            "strategies": [],
                            "combos": [],
                            "forced": "archetype" in deck,
                        }
                    )
                sink({"type": "turn_start", "seat": 0, "turn": 1})
                for seat in range(n):
                    sink(
                        {
                            "type": "draw",
                            "from": "Library",
                            "to": "Hand",
                            "card": {"card": f"Spell {order[seat]}", "id": 100 + seat, "owner": seat},
                        }
                    )
                sink({"type": "game_end", "turn": 5})
            players = []
            out = 0
            for s in range(n):
                p: dict[str, Any] = {
                    "seat": s,
                    "slot": order[s],
                    "won": s == w,
                    "mulligans": 0,
                    "final_life": 10 if s == w else 0,
                }
                if s != w:
                    out += 1
                    p.update(
                        elimination_order=out,
                        elimination_round=5,
                        elimination_cause="LifeReachedZero",
                        last_loss_combat=True,
                        eliminated_by_seat=w,
                    )
                players.append(p)
            self.played += 1
            if self.on_game:
                self.on_game(self.played)
            yield (
                req,
                {
                    "type": "result",
                    "game_id": req["game_id"],
                    "seed": req["seed"],
                    "end_reason": "win",
                    "winner_seat": w,
                    "winner_slot": order[w],
                    "win_round": 5,
                    "rounds": 5,
                    "duration_ms": 10,
                    "players": players,
                },
            )


def make_settings(tmp: Path, **changes: Any) -> Settings:
    base = Settings(
        database_url="sqlite://",
        redis_url="redis://unused",
        web_url="http://web.test",
        storage_dir=tmp / "storage",
        smtp_url=None,
        email_from="test <noreply@test>",
        outbox_dir=tmp / "outbox",
        google_client_id=None,
        google_client_secret=None,
        vapid_private_key=None,
        vapid_public_key=None,
        vapid_subject="mailto:admin@test",
        deep_runs_per_day=2,
        cookie_secure=False,
        session_days=30,
        bridges=1,
    )
    return replace(base, **changes)


class Env:
    def __init__(self, tmp: Path, **cfg_changes: Any) -> None:
        self.cfg = make_settings(tmp, **cfg_changes)
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool, future=True
        )
        Base.metadata.create_all(engine)
        self.sessions: sessionmaker[Session] = sessionmaker(engine, expire_on_commit=False)
        self.queued: list[int] = []
        self.http: Any = None
        self.app = create_app(self.cfg, self.sessions, self.queued.append, http=_LazyHttp(self))
        self.client = TestClient(self.app, base_url="http://api.test")

    def outbox(self) -> list[dict[str, str]]:
        return read_outbox(self.cfg.outbox_dir)

    def sign_in(self, email: str = "player@example.com", client: TestClient | None = None) -> TestClient:
        c = client or self.client
        assert c.post("/auth/magic-link", json={"email": email}).status_code == 202
        link = self.outbox()[-1]["text"]
        token = link.split("token=")[1].split()[0]
        r = c.post("/auth/verify", json={"token": token})
        assert r.status_code == 200, r.text
        return c

    def new_client(self) -> TestClient:
        return TestClient(self.app, base_url="http://api.test")


class _LazyHttp:
    """Lets a test swap the outbound HTTP client after the app is built."""

    def __init__(self, env: Env) -> None:
        self.env = env

    def __getattr__(self, name: str) -> Any:
        return getattr(self.env.http, name)


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    # The in-memory database is one connection shared by every thread, so the batch's stop watcher
    # mustn't query it while the job is writing. Cancels are still seen after each game.
    from app.runs import batch

    monkeypatch.setattr(batch, "STOP_POLL_S", 3600.0)
    return Env(tmp_path)


DECK_TEXT = "Commander\n1 Cmdr {i}\nDeck\n99 Forest\n"
