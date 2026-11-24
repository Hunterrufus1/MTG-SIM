from datetime import timedelta
from typing import Any

from conftest import Env
from sqlalchemy import select

from app.models import LoginToken
from app.models.base import utcnow


def test_magic_link_signs_in_once(env: Env) -> None:
    assert env.client.get("/auth/me").status_code == 401
    env.client.post("/auth/magic-link", json={"email": "  Player@Example.com "})
    mail = env.outbox()[-1]
    assert mail["to"] == "player@example.com"
    assert "http://web.test/auth/verify?token=" in mail["text"]
    token = mail["text"].split("token=")[1].split()[0]
    r = env.client.post("/auth/verify", json={"token": token})
    assert r.status_code == 200 and r.json()["email"] == "player@example.com"
    assert "httponly" in r.headers["set-cookie"].lower()
    assert env.client.get("/auth/me").json()["email"] == "player@example.com"
    # the link works only once
    assert env.new_client().post("/auth/verify", json={"token": token}).status_code == 400


def test_expired_link_is_refused(env: Env) -> None:
    env.client.post("/auth/magic-link", json={"email": "a@example.com"})
    token = env.outbox()[-1]["text"].split("token=")[1].split()[0]
    with env.sessions() as s:
        tok = s.scalar(select(LoginToken))
        assert tok is not None
        tok.expires_at = utcnow() - timedelta(minutes=1)
        s.commit()
    assert env.client.post("/auth/verify", json={"token": token}).status_code == 400


def test_magic_link_rate_limit_is_silent(env: Env) -> None:
    for _ in range(7):
        assert env.client.post("/auth/magic-link", json={"email": "a@example.com"}).status_code == 202
    assert len(env.outbox()) == 5


def test_bad_email_rejected(env: Env) -> None:
    assert env.client.post("/auth/magic-link", json={"email": "not-an-email"}).status_code == 422


def test_logout_ends_session(env: Env) -> None:
    c = env.sign_in()
    assert c.post("/auth/logout").status_code == 204
    assert c.get("/auth/me").status_code == 401


class FakeResp:
    def __init__(self, status: int, data: dict[str, Any]) -> None:
        self.status_code = status
        self._data = data

    def json(self) -> dict[str, Any]:
        return self._data


class FakeGoogle:
    def __init__(self, verified: bool = True) -> None:
        self.verified = verified
        self.posts: list[dict[str, Any]] = []

    def post(self, url: str, data: dict[str, Any]) -> FakeResp:
        self.posts.append(data)
        return FakeResp(200, {"access_token": "at"})

    def get(self, url: str, headers: dict[str, str]) -> FakeResp:
        return FakeResp(200, {"sub": "g-123", "email": "G@Example.com", "email_verified": self.verified})


def test_google_sign_in(tmp_path: Any) -> None:
    env = Env(tmp_path, google_client_id="cid", google_client_secret="secret")
    env.http = FakeGoogle()
    assert env.client.get("/auth/providers").json() == {"email": True, "google": True}
    r = env.client.get("/auth/google/start", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].startswith("https://accounts.google.com/")
    state = r.cookies.get("mtgsim_oauth_state") or env.client.cookies.get("mtgsim_oauth_state")
    assert state
    # a wrong state is refused
    bad = env.client.get(
        "/auth/google/callback", params={"code": "c", "state": "nope"}, follow_redirects=False
    )
    assert bad.status_code == 400
    ok = env.client.get("/auth/google/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert ok.status_code == 302 and ok.headers["location"] == "http://web.test/"
    assert env.http.posts[0]["redirect_uri"] == "http://web.test/api/auth/google/callback"
    me = env.client.get("/auth/me").json()
    assert me["email"] == "g@example.com" and me["auth_provider"] == "google"


def test_google_needs_verified_email(tmp_path: Any) -> None:
    env = Env(tmp_path, google_client_id="cid", google_client_secret="secret")
    env.http = FakeGoogle(verified=False)
    r = env.client.get("/auth/google/start", follow_redirects=False)
    state = env.client.cookies.get("mtgsim_oauth_state")
    r = env.client.get("/auth/google/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 400


def test_google_off_without_config(env: Env) -> None:
    assert env.client.get("/auth/google/start", follow_redirects=False).status_code == 404
