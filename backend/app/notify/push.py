"""Browser push (Web Push with VAPID keys, no paid service). ``mtgsim vapid`` makes a key pair."""

from __future__ import annotations

import base64
import json
from typing import Any

from app.config import Settings


class PushGone(Exception):
    """The browser dropped the subscription (HTTP 404/410); delete it."""


def push_configured(cfg: Settings) -> bool:
    return bool(cfg.vapid_private_key and cfg.vapid_public_key)


def send_push(cfg: Settings, endpoint: str, p256dh: str, auth: str, payload: dict[str, Any]) -> None:
    from pywebpush import WebPushException, webpush

    try:
        webpush(
            subscription_info={"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}},
            data=json.dumps(payload),
            vapid_private_key=cfg.vapid_private_key,
            vapid_claims={"sub": cfg.vapid_subject},
            ttl=24 * 3600,
        )
    except WebPushException as e:
        status = getattr(e.response, "status_code", None)
        if status in (404, 410):
            raise PushGone(endpoint) from e
        raise


def make_vapid_keys() -> tuple[str, str]:
    """(private key PEM-less base64url, public key base64url) for the env vars."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    priv = key.private_numbers().private_value.to_bytes(32, "big")
    pub = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )

    def b64(b: bytes) -> str:
        return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

    return b64(priv), b64(pub)
