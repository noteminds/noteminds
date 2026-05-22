"""Offline license tokens — HMAC-signed JSON envelopes.

When activation succeeds, we hand the client a token they cache locally. The
client trusts a token for as long as it stays within `exp` and the signature
verifies. This lets the app run fully offline between revalidations.

HMAC is enough — we don't need public-key verification because only the
license server ever issues tokens, and only the license server validates them
on revalidate. The signing secret lives in env (NOTEMINDS_LICENSE_SECRET) and
must be set in production.
"""
import base64
import hashlib
import hmac
import json
import os
import time

# Dev fallback only — production MUST set NOTEMINDS_LICENSE_SECRET to a
# 32+ byte random value. If anyone ever ships with this default, every license
# in the wild becomes forgeable.
_SECRET = os.environ.get("NOTEMINDS_LICENSE_SECRET", "dev-do-not-ship").encode()

TOKEN_TTL_SECONDS = 30 * 24 * 3600  # revalidate every 30 days


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _b64dec(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def issue(license_key: str, machine_id: str) -> dict:
    payload = {
        "lic": license_key,
        "mid": machine_id,
        "iat": int(time.time()),
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_SECRET, body.encode(), hashlib.sha256).digest())
    return {"token": f"{body}.{sig}", "expires_at": payload["exp"]}


def verify(token: str) -> dict | None:
    try:
        body, sig = token.split(".", 1)
    except ValueError:
        return None
    expected = _b64(hmac.new(_SECRET, body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    payload = json.loads(_b64dec(body))
    if payload.get("exp", 0) < time.time():
        return None
    return payload
