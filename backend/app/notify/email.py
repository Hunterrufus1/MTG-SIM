"""Send email over plain SMTP, so any provider (Postmark, SES, Gmail, a local Mailpit) works unchanged.

``MTGSIM_SMTP_URL`` picks the server: ``smtp://user:pass@host:587?starttls=1`` or
``smtps://user:pass@host:465``. With no URL set, each email is written to the outbox folder and logged
instead, which is what development and the tests use.
"""

from __future__ import annotations

import json
import logging
import smtplib
import time
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from app.config import Settings

log = logging.getLogger("mtgsim.email")


def send_email(cfg: Settings, to: str, subject: str, text: str) -> None:
    msg = EmailMessage()
    msg["From"] = cfg.email_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    if not cfg.smtp_url:
        _to_outbox(cfg.outbox_dir, to, subject, text)
        return
    u = urlparse(cfg.smtp_url)
    host = u.hostname or "localhost"
    starttls = parse_qs(u.query).get("starttls", ["0"])[0] in ("1", "true", "yes")
    if u.scheme == "smtps":
        server: smtplib.SMTP = smtplib.SMTP_SSL(host, u.port or 465, timeout=30)
    elif u.scheme == "smtp":
        server = smtplib.SMTP(host, u.port or 25, timeout=30)
    else:
        raise ValueError(f"MTGSIM_SMTP_URL must start with smtp:// or smtps://, not {u.scheme}://")
    with server:
        if starttls:
            server.starttls()
        if u.username:
            server.login(unquote(u.username), unquote(u.password or ""))
        server.send_message(msg)


def _to_outbox(folder: Path, to: str, subject: str, text: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{time.time_ns()}.json"
    path.write_text(json.dumps({"to": to, "subject": subject, "text": text}))
    log.info("email to %s (no SMTP configured; saved to %s): %s", to, path, subject)


def read_outbox(folder: Path) -> list[dict[str, str]]:
    """The emails saved to the outbox, oldest first (for tests and development)."""
    if not folder.exists():
        return []
    return [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))]
