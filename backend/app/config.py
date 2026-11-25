"""Settings for the API and workers, read from environment variables (all optional in development)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def _int(name: str, default: int) -> int:
    v = os.environ.get(name)
    return int(v) if v else default


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    return default if v is None or v == "" else v.lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str
    # Where the browser reaches the site. Links in emails point here.
    web_url: str
    storage_dir: Path
    # Email: smtp://user:pass@host:port (add ?starttls=1 or use smtps://). Unset: emails go to the outbox
    # folder and the log, for development.
    smtp_url: str | None
    email_from: str
    outbox_dir: Path
    google_client_id: str | None
    google_client_secret: str | None
    vapid_private_key: str | None
    vapid_public_key: str | None
    vapid_subject: str
    deep_runs_per_day: int
    cookie_secure: bool
    session_days: int
    bridges: int  # warm engine bridges per worker

    @classmethod
    def from_env(cls) -> Settings:
        storage = Path(os.environ.get("MTGSIM_STORAGE_DIR", "storage"))
        return cls(
            database_url=os.environ.get(
                "MTGSIM_DATABASE_URL", "postgresql+psycopg://mtgsim:mtgsim@localhost:5432/mtgsim"
            ),
            redis_url=os.environ.get("MTGSIM_REDIS_URL", "redis://localhost:6379/0"),
            web_url=os.environ.get("MTGSIM_WEB_URL", "http://localhost:3000").rstrip("/"),
            storage_dir=storage,
            smtp_url=os.environ.get("MTGSIM_SMTP_URL") or None,
            email_from=os.environ.get("MTGSIM_EMAIL_FROM", "mtg-sim <noreply@localhost>"),
            outbox_dir=Path(os.environ.get("MTGSIM_OUTBOX_DIR", str(storage / "outbox"))),
            google_client_id=os.environ.get("MTGSIM_GOOGLE_CLIENT_ID") or None,
            google_client_secret=os.environ.get("MTGSIM_GOOGLE_CLIENT_SECRET") or None,
            vapid_private_key=os.environ.get("MTGSIM_VAPID_PRIVATE_KEY") or None,
            vapid_public_key=os.environ.get("MTGSIM_VAPID_PUBLIC_KEY") or None,
            vapid_subject=os.environ.get("MTGSIM_VAPID_SUBJECT", "mailto:admin@localhost"),
            deep_runs_per_day=_int("MTGSIM_DEEP_RUNS_PER_DAY", 0),  # 0: no limit
            cookie_secure=_bool("MTGSIM_COOKIE_SECURE", False),
            session_days=_int("MTGSIM_SESSION_DAYS", 30),
            bridges=_int("MTGSIM_BRIDGES", max(1, len(os.sched_getaffinity(0)))),
        )


@lru_cache(maxsize=1)
def settings() -> Settings:
    return Settings.from_env()
