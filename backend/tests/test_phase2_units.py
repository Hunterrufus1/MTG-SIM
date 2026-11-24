from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from conftest import Env, GamePool, make_settings
from sqlalchemy import select
from test_batch import decks

from app.models import Notification, PushSubscription, Run, User
from app.notify import email as email_mod
from app.notify import push as push_mod
from app.notify.email import send_email
from app.notify.runs import notify_run_finished
from app.runs.batch import run_batch
from app.runs.report import blunders_from_json, blunders_to_json, usage_from_json, usage_to_json
from app.runs.rules import preset
from app.stats.blunders import GameBlunders
from app.stats.cards import CardUsage
from app.stats.core import significance, who_eliminates_whom
from app.stats.model import GameSummary, PlayerSummary


def game(winner: int | None, killed_by: dict[int, int], slots: int = 4) -> GameSummary:
    players = tuple(
        PlayerSummary(
            slot=s, seat=s, mulligans=0, won=s == winner, final_life=0, eliminated_by_slot=killed_by.get(s)
        )
        for s in range(slots)
    )
    return GameSummary(
        0, 1, tuple(range(slots)), "win" if winner is not None else "draw", winner, 5, 5, 1, players
    )


def test_who_eliminates_whom() -> None:
    games = [game(0, {1: 0, 2: 0, 3: 2}), game(1, {0: 1, 2: 1, 3: 1}), game(None, {})]
    m = who_eliminates_whom(games, 4)
    assert m[0][1].successes == 1 and m[0][1].trials == 3
    assert m[1][3].successes == 1 and m[2][3].successes == 1
    assert all(m[i][i].successes == 0 for i in range(4))


def test_significance_detects_a_clear_gap() -> None:
    games = (
        [game(0, {}) for _ in range(60)] + [game(1, {}) for _ in range(20)] + [game(2, {}) for _ in range(20)]
    )
    pairs = {(p["a"], p["b"]): p for p in significance(games, 4)}
    assert len(pairs) == 6
    assert pairs[(0, 1)]["significant"] and pairs[(0, 1)]["diff"] == pytest.approx(0.4)
    assert not pairs[(1, 2)]["significant"] and pairs[(1, 2)]["p"] == 1.0
    # Holm never makes a p-value smaller
    assert all(p["p_holm"] >= p["p"] for p in pairs.values())


def test_significance_uses_multinomial_variance() -> None:
    # 2 decks, 100 games, 55 vs 45 wins: diff 0.1, var (1 - 0.01)/100, z ~ 1.005, p ~ 0.315
    games = [game(0, {}, 2) for _ in range(55)] + [game(1, {}, 2) for _ in range(45)]
    (p,) = significance(games, 2)
    assert p["p"] == pytest.approx(0.3149, abs=1e-3)


def test_run_batch_stops_when_asked(tmp_path: Path) -> None:
    calls = []

    def stop() -> bool:
        calls.append(1)
        return len(calls) >= 3

    res = run_batch(GamePool(), decks(4), preset("standard", "4p"), 20, 1, tmp_path, should_stop=stop)  # type: ignore[arg-type]
    assert res.stopped and len(res.records) == 3


def test_round_trips() -> None:
    u = CardUsage(drawn={0: {"A", "B"}, 2: {"C"}}, cast={0: {"A"}})
    assert usage_from_json(usage_to_json(u)) == u
    b = GameBlunders(by_seat={1: Counter({"bad_attack": 2})}, turns_by_seat=Counter({0: 5, 1: 5}))
    b.add(0, "unused_mana", 3, "x")
    back = blunders_from_json(blunders_to_json(b))
    assert back.by_seat == b.by_seat and back.turns_by_seat == b.turns_by_seat and back.examples == b.examples


class FakeSMTP:
    instances: list["FakeSMTP"] = []

    def __init__(self, host: str, port: int, timeout: int) -> None:
        self.host, self.port = host, port
        self.tls = False
        self.login_args: tuple[str, str] | None = None
        self.sent: list[Any] = []
        FakeSMTP.instances.append(self)

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *a: object) -> None:
        pass

    def starttls(self) -> None:
        self.tls = True

    def login(self, u: str, p: str) -> None:
        self.login_args = (u, p)

    def send_message(self, msg: Any) -> None:
        self.sent.append(msg)


def test_smtp_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(email_mod.smtplib, "SMTP", FakeSMTP)
    cfg = make_settings(tmp_path, smtp_url="smtp://me%40x.com:p%40ss@mail.test:587?starttls=1")
    send_email(cfg, "you@example.com", "Hi", "body")
    s = FakeSMTP.instances[-1]
    assert (s.host, s.port, s.tls, s.login_args) == ("mail.test", 587, True, ("me@x.com", "p@ss"))
    assert s.sent[0]["To"] == "you@example.com" and s.sent[0]["Subject"] == "Hi"
    with pytest.raises(ValueError):
        send_email(make_settings(tmp_path, smtp_url="http://nope"), "a@b.co", "x", "y")


def test_push_on_finish_and_gone_subscriptions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = Env(tmp_path, vapid_private_key="priv", vapid_public_key="pub")
    sent: list[tuple[str, dict[str, Any]]] = []

    def fake_send(cfg: Any, endpoint: str, p256dh: str, auth: str, payload: dict[str, Any]) -> None:
        if "gone" in endpoint:
            raise push_mod.PushGone(endpoint)
        sent.append((endpoint, payload))

    monkeypatch.setattr("app.notify.runs.send_push", fake_send)
    c = env.sign_in()
    assert c.get("/push/key").json() == {"public_key": "pub"}
    for ep in ("https://push.test/ok", "https://push.test/gone"):
        assert (
            c.post("/push/subscribe", json={"endpoint": ep, "keys": {"p256dh": "k", "auth": "a"}}).status_code
            == 201
        )
    assert (
        c.post(
            "/push/subscribe", json={"endpoint": "http://x", "keys": {"p256dh": "k", "auth": "a"}}
        ).status_code
        == 422
    )
    with env.sessions() as s:
        user = s.scalar(select(User))
        assert user is not None
        run = Run(
            user_id=user.id, format="4p", rules={}, game_count=1000, status="finished", ai_version="t", seed=1
        )
        s.add(run)
        s.commit()
        notify_run_finished(s, env.cfg, run)
        s.commit()
        assert sent == [
            (
                "https://push.test/ok",
                {
                    "title": "Your 1000-game run is ready",
                    "body": "0 games played.",
                    "url": f"http://web.test/runs/{run.id}",
                },
            )
        ]
        assert [p.endpoint for p in s.scalars(select(PushSubscription))] == ["https://push.test/ok"]
        assert sorted(n.channel for n in s.scalars(select(Notification))) == ["email", "push", "push"]


def test_push_off_without_keys(env: Env) -> None:
    c = env.sign_in()
    assert c.get("/push/key").json() == {"public_key": None}
    r = c.post("/push/subscribe", json={"endpoint": "https://p.test/x", "keys": {"p256dh": "k", "auth": "a"}})
    assert r.status_code == 404


def test_vapid_keys_are_usable() -> None:
    priv, pub = push_mod.make_vapid_keys()
    assert len(priv) == 43 and len(pub) == 87


def test_cancel_stops_games_in_progress_without_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading
    import time

    from app.engine.bridge import BridgeError
    from app.runs import batch as batch_mod

    monkeypatch.setattr(batch_mod, "STOP_POLL_S", 0.05)

    class SlowPool(GamePool):
        """The first game finishes; the second would run for an hour unless aborted."""

        def __init__(self) -> None:
            super().__init__()
            self.second_started = threading.Event()
            self.killed = threading.Event()

        def abort(self) -> None:
            super().abort()
            self.killed.set()

        def map_games(self, requests: Any, on_event: Any = None) -> Any:
            reqs = list(requests)
            yield from super().map_games(reqs[:1], on_event)
            if on_event:
                on_event(reqs[1])
            self.second_started.set()  # the user presses cancel while this game plays
            self.killed.wait(3600)
            yield reqs[1], BridgeError("stopped: the run was cancelled")

    pool = SlowPool()
    t0 = time.monotonic()
    res = run_batch(
        pool,  # type: ignore[arg-type]
        decks(4),
        preset("standard", "4p"),
        20,
        1,
        tmp_path,
        should_stop=pool.second_started.is_set,
    )
    assert time.monotonic() - t0 < 10
    assert pool.aborted and res.stopped
    assert [r.index for r in res.records] == [0]
    # the killed game isn't saved, so a resumed run plays it again
    assert not (tmp_path / "games" / "0001.jsonl.gz").exists()
    assert not (tmp_path / "games" / "0001.live.jsonl").exists()


def test_a_game_that_crashed_mid_game_keeps_its_error(tmp_path: Path) -> None:
    from app.runs.batch import GameRecord
    from app.runs.store import save_game

    req = {"game_id": "0000", "seat_order": [0, 1, 2, 3], "seed": 1}
    _, res = next(iter(GamePool().map_games([req])))
    res = {
        **res,
        "index": 0,
        "seat_order": [0, 1, 2, 3],
        "end_reason": "error",
        "winner_seat": None,
        "error": "java.lang.NullPointerException at x",
    }
    run = Run(id=1, games_done=0, games_failed=0)
    g = save_game(Env(tmp_path).sessions(), run, GameRecord(0, 1, [0, 1, 2, 3], res, None, None))
    assert g.end_reason == "error" and g.error == "java.lang.NullPointerException at x"
