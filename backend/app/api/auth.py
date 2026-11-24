"""Sign-in by email magic link or Google, and sign-out. Sessions are an httpOnly cookie."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import DB, SESSION_COOKIE, Cfg, CurrentUser, hash_token, http_client, new_token
from app.config import Settings
from app.models import LoginToken, User, UserSession
from app.models.base import utcnow
from app.notify.email import send_email

router = APIRouter(prefix="/auth", tags=["auth"])

TOKEN_MINUTES = 15
TOKENS_PER_HOUR = 5
STATE_COOKIE = "mtgsim_oauth_state"
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"


class MagicLinkIn(BaseModel):
    email: str


class VerifyIn(BaseModel):
    token: str


class UserOut(BaseModel):
    id: int
    email: str
    auth_provider: str


def _norm_email(email: str) -> str:
    e = email.strip().lower()
    local, _, domain = e.partition("@")
    if not local or "." not in domain or " " in e or len(e) > 320:
        raise HTTPException(422, "that doesn't look like an email address")
    return e


def _aware(dt: Any) -> Any:
    return dt if dt.tzinfo else dt.replace(tzinfo=utcnow().tzinfo)


def start_session(db: Session, cfg: Settings, user: User, response: Response, user_agent: str | None) -> None:
    token = new_token()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=utcnow() + timedelta(days=cfg.session_days),
            user_agent=(user_agent or "")[:300],
        )
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=cfg.session_days * 86400,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.post("/magic-link", status_code=202)
def magic_link(body: MagicLinkIn, db: DB, cfg: Cfg) -> dict[str, str]:
    """Email a sign-in link. Always answers the same way, so it doesn't reveal who has an account."""
    email = _norm_email(body.email)
    recent = db.scalar(
        select(func.count())
        .select_from(LoginToken)
        .where(LoginToken.email == email, LoginToken.created_at > utcnow() - timedelta(hours=1))
    )
    if (recent or 0) < TOKENS_PER_HOUR:
        token = new_token()
        db.add(
            LoginToken(
                email=email,
                token_hash=hash_token(token),
                expires_at=utcnow() + timedelta(minutes=TOKEN_MINUTES),
            )
        )
        db.commit()
        link = f"{cfg.web_url}/auth/verify?token={token}"
        send_email(
            cfg,
            email,
            "Sign in to mtg-sim",
            f"Open this link to sign in (it works once, for {TOKEN_MINUTES} minutes):\n\n{link}\n\n"
            "If you didn't ask for this, ignore this email.\n",
        )
    return {"status": "sent"}


@router.post("/verify", response_model=UserOut)
def verify(body: VerifyIn, request: Request, response: Response, db: DB, cfg: Cfg) -> User:
    tok = db.scalar(select(LoginToken).where(LoginToken.token_hash == hash_token(body.token)))
    if tok is None or tok.used_at is not None or _aware(tok.expires_at) < utcnow():
        raise HTTPException(400, "this sign-in link has expired or was already used; ask for a new one")
    tok.used_at = utcnow()
    user = db.scalar(select(User).where(User.email == tok.email))
    if user is None:
        user = User(email=tok.email, auth_provider="email")
        db.add(user)
        db.flush()
    start_session(db, cfg, user, response, request.headers.get("user-agent"))
    db.commit()
    return user


@router.post("/logout", status_code=204)
def logout(response: Response, db: DB, mtgsim_session: Annotated[str | None, Cookie()] = None) -> Response:
    if mtgsim_session:
        sess = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(mtgsim_session)))
        if sess:
            db.delete(sess)
            db.commit()
    response.status_code = 204
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user


@router.get("/providers")
def providers(cfg: Cfg) -> dict[str, bool]:
    return {"email": True, "google": bool(cfg.google_client_id and cfg.google_client_secret)}


def _google_redirect_uri(cfg: Settings) -> str:
    return f"{cfg.web_url}/api/auth/google/callback"


@router.get("/google/start")
def google_start(cfg: Cfg) -> RedirectResponse:
    if not (cfg.google_client_id and cfg.google_client_secret):
        raise HTTPException(404, "Google sign-in isn't set up on this server")
    state = new_token()
    params = {
        "client_id": cfg.google_client_id,
        "redirect_uri": _google_redirect_uri(cfg),
        "response_type": "code",
        "scope": "openid email",
        "state": state,
        "prompt": "select_account",
    }
    resp = RedirectResponse(f"{GOOGLE_AUTH}?{urlencode(params)}", status_code=302)
    resp.set_cookie(
        STATE_COOKIE, state, max_age=600, httponly=True, secure=cfg.cookie_secure, samesite="lax", path="/"
    )
    return resp


@router.get("/google/callback")
def google_callback(
    request: Request,
    db: DB,
    cfg: Cfg,
    http: Annotated[Any, Depends(http_client)],
    code: str = "",
    state: str = "",
    mtgsim_oauth_state: Annotated[str | None, Cookie()] = None,
) -> RedirectResponse:
    if not (cfg.google_client_id and cfg.google_client_secret):
        raise HTTPException(404, "Google sign-in isn't set up on this server")
    if not code or not state or state != mtgsim_oauth_state:
        raise HTTPException(400, "sign-in expired; try again")
    tok = http.post(
        GOOGLE_TOKEN,
        data={
            "code": code,
            "client_id": cfg.google_client_id,
            "client_secret": cfg.google_client_secret,
            "redirect_uri": _google_redirect_uri(cfg),
            "grant_type": "authorization_code",
        },
    )
    if tok.status_code != 200:
        raise HTTPException(400, "Google didn't accept the sign-in; try again")
    info = http.get(GOOGLE_USERINFO, headers={"Authorization": f"Bearer {tok.json()['access_token']}"})
    if info.status_code != 200:
        raise HTTPException(400, "couldn't read your Google account")
    data = info.json()
    sub, email = str(data.get("sub", "")), str(data.get("email", "")).lower()
    if not sub or not email or not data.get("email_verified"):
        raise HTTPException(400, "your Google account has no verified email")
    user = db.scalar(select(User).where(User.google_sub == sub)) or db.scalar(
        select(User).where(User.email == email)
    )
    if user is None:
        user = User(email=email, auth_provider="google", google_sub=sub)
        db.add(user)
        db.flush()
    elif user.google_sub is None:
        user.google_sub = sub
    resp = RedirectResponse(f"{cfg.web_url}/", status_code=302)
    start_session(db, cfg, user, resp, request.headers.get("user-agent"))
    resp.delete_cookie(STATE_COOKIE, path="/")
    db.commit()
    return resp
