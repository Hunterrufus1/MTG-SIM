"""Browser push subscriptions."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DB, Cfg, CurrentUser
from app.models import PushSubscription
from app.notify.push import push_configured

router = APIRouter(prefix="/push", tags=["push"])


@router.get("/key")
def public_key(cfg: Cfg) -> dict[str, str | None]:
    return {"public_key": cfg.vapid_public_key if push_configured(cfg) else None}


class Keys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class SubscribeIn(BaseModel):
    endpoint: str = Field(max_length=2000)
    keys: Keys


@router.post("/subscribe", status_code=201)
def subscribe(body: SubscribeIn, db: DB, user: CurrentUser, cfg: Cfg) -> dict[str, bool]:
    if not push_configured(cfg):
        raise HTTPException(404, "browser notifications aren't set up on this server")
    if not body.endpoint.startswith("https://"):
        raise HTTPException(422, "push endpoint must be https")
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if sub is None:
        db.add(
            PushSubscription(
                user_id=user.id, endpoint=body.endpoint, p256dh=body.keys.p256dh, auth=body.keys.auth
            )
        )
    else:
        sub.user_id, sub.p256dh, sub.auth = user.id, body.keys.p256dh, body.keys.auth
    db.commit()
    return {"subscribed": True}


class UnsubscribeIn(BaseModel):
    endpoint: str


@router.post("/unsubscribe")
def unsubscribe(body: UnsubscribeIn, db: DB, user: CurrentUser) -> dict[str, bool]:
    sub = db.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == body.endpoint, PushSubscription.user_id == user.id
        )
    )
    if sub:
        db.delete(sub)
        db.commit()
    return {"subscribed": False}
