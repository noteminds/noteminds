"""Lemon Squeezy webhook ingestion.

LS posts events as JSON with an `X-Signature` header containing the
hex-encoded HMAC-SHA256 of the raw body, signed with the webhook secret set
in the LS dashboard.

We only act on `license_key_created` — that's the event that carries the
actual license key string LS generated for a paid order. `order_created`
fires first but doesn't have the key yet, so we ignore it.
"""
import hmac
import hashlib
import os
from typing import Optional


def _secret() -> bytes:
    # Read lazily so tests can set the env var before import-time wouldn't matter.
    return os.environ.get("LEMON_WEBHOOK_SECRET", "").encode()


def verify_signature(raw_body: bytes, header_sig: Optional[str]) -> bool:
    if not header_sig:
        return False
    secret = _secret()
    if not secret:
        # Refuse to accept anything if the server wasn't configured — fail
        # closed beats fail open for billing webhooks.
        return False
    expected = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header_sig.strip())


def extract_license(payload: dict) -> Optional[dict]:
    """Pull the fields we care about out of an LS webhook payload.

    Returns None if this event isn't a `license_key_created` or the payload
    shape doesn't match what we expect — we'd rather skip silently and 200
    than crash on a payload variant.
    """
    meta = payload.get("meta") or {}
    if meta.get("event_name") != "license_key_created":
        return None

    data = payload.get("data") or {}
    attrs = data.get("attributes") or {}
    key = attrs.get("key")
    email = attrs.get("user_email")
    order_id = attrs.get("order_id")
    if not key or not email:
        return None
    return {
        "license_key": str(key),
        "email": str(email),
        "lemon_order_id": str(order_id) if order_id is not None else None,
    }
