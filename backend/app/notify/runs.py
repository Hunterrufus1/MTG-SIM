"""Tell a user their run finished: one email, and a push to each browser they subscribed."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Notification, PushSubscription, Run, User
from app.models.base import utcnow
from app.notify.email import send_email
from app.notify.push import PushGone, push_configured, send_push

log = logging.getLogger("mtgsim.notify")


def run_message(cfg: Settings, run: Run) -> tuple[str, str, str]:
    """(subject, body, link)."""
    link = f"{cfg.web_url}/runs/{run.id}"
    names = " vs ".join(rd.name for rd in run.decks)
    prefix = f"{names}: " if names else ""
    if run.status == "finished":
        subject = f"Your {run.game_count}-game run is ready"
        body = f"{prefix}{run.games_done} games played"
        if run.games_failed:
            body += f", {run.games_failed} failed"
        body += "."
    else:
        subject = f"Your {run.game_count}-game run failed"
        body = f"{prefix}{run.error or 'the run stopped with an error'}."
    return subject, body, link


def notify_run_finished(session: Session, cfg: Settings, run: Run) -> None:
    user = session.get(User, run.user_id)
    if user is None:
        return
    subject, body, link = run_message(cfg, run)
    note = Notification(user_id=user.id, run_id=run.id, channel="email")
    try:
        send_email(cfg, user.email, subject, f"{body}\n\nOpen the report: {link}\n")
        note.sent_at = utcnow()
    except Exception as e:
        log.exception("email for run %s failed", run.id)
        note.error = str(e)
    session.add(note)
    if not push_configured(cfg):
        return
    subs = session.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id)).all()
    for sub in subs:
        pn = Notification(user_id=user.id, run_id=run.id, channel="push")
        try:
            send_push(cfg, sub.endpoint, sub.p256dh, sub.auth, {"title": subject, "body": body, "url": link})
            pn.sent_at = utcnow()
        except PushGone:
            session.delete(sub)
            pn.error = "subscription gone"
        except Exception as e:
            log.exception("push for run %s failed", run.id)
            pn.error = str(e)
        session.add(pn)
