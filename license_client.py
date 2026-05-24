"""Client-side license handling for NoteMinds.

Trust model:
    - The license server signs offline tokens with HMAC. The client does NOT
      have the signing secret, so it cannot verify signatures locally — by
      design. The token is treated as an opaque bearer credential whose `exp`
      claim is the client's only local check. Tampering with the payload to
      extend `exp` would invalidate the signature, and the server rejects
      tampered tokens on the next revalidate call.
    - Worst case offline-pirate window is one revalidation period (30 days).
      Acceptable for MVP; a determined attacker could patch the binary anyway.

Storage:
    license.json lives in DATA_DIR (~/.noteminds) so reinstall preserves it.
    Format:
        {
          "license_key": "LS-XXXX-...",
          "machine_id":  "uuid4",
          "token":       "body.sig",
          "expires_at":  1736000000,
          "last_check":  1733000000
        }
"""
from __future__ import annotations

import base64
import json
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

import requests

from config import DATA_DIR


def _safe_json(response) -> Optional[dict]:
    """Return parsed JSON or None — never raise. Hetzner's Caddy occasionally
    returns plain-text or HTML error pages during deploys; we'd rather show
    a clean message than a Python traceback in Settings UI."""
    try:
        parsed = response.json()
    except (ValueError, json.JSONDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _safe_detail(response, fallback: str) -> str:
    body = _safe_json(response)
    if body and isinstance(body.get("detail"), str):
        return body["detail"]
    return fallback


def _log_network(endpoint: str, kind: str, status: str, detail: str = "") -> None:
    """Best-effort hook into privacy_monitor. Failures are swallowed — the
    network log is for transparency, not correctness, and license_client must
    never fail because logging is broken."""
    try:
        import privacy_monitor
        privacy_monitor.record_network_call(endpoint, kind, status, detail)
    except Exception:
        pass

LICENSE_FILE = DATA_DIR / "license.json"
DEFAULT_SERVER_URL = os.environ.get(
    "NOTEMINDS_LICENSE_SERVER", "https://license.noteminds.app"
)
REQUEST_TIMEOUT = 15  # seconds — keep low so a dead server doesn't freeze app boot
REVALIDATE_AFTER_DAYS = 25  # token TTL is 30; refresh a few days early when online

State = Literal["unactivated", "active", "expired", "revoked", "network_error"]


@dataclass
class LicenseStatus:
    state: State
    license_key: Optional[str] = None
    expires_at: Optional[int] = None
    detail: Optional[str] = None

    @property
    def is_active(self) -> bool:
        return self.state == "active"


def _b64dec(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def _parse_exp(token: str) -> Optional[int]:
    """Read `exp` out of a token without verifying signature.

    Returns None on any decoding error — caller should treat that as expired.
    """
    try:
        body, _sig = token.split(".", 1)
        payload = json.loads(_b64dec(body))
        return int(payload.get("exp", 0))
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _load() -> Optional[dict]:
    try:
        return json.loads(LICENSE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None


def _save(data: dict) -> None:
    LICENSE_FILE.parent.mkdir(parents=True, exist_ok=True)
    LICENSE_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    _status_cache_invalidate()


_status_cache: Optional[LicenseStatus] = None
_status_cache_mtime: Optional[float] = None


def _status_cache_invalidate() -> None:
    global _status_cache, _status_cache_mtime
    _status_cache = None
    _status_cache_mtime = None


def _license_file_mtime() -> Optional[float]:
    try:
        return LICENSE_FILE.stat().st_mtime
    except OSError:
        return None


def get_machine_id() -> str:
    """Stable per-install identifier. Persisted alongside the license so the
    server sees the same machine_id across activations of this install."""
    data = _load() or {}
    mid = data.get("machine_id")
    if mid:
        return mid
    mid = uuid.uuid4().hex
    data["machine_id"] = mid
    _save(data)
    return mid


def status() -> LicenseStatus:
    """Pure-local check — no network. Use this on app boot to gate features.

    Cached in-process; invalidated by `_save` (i.e. activate/revalidate/deactivate).
    Re-evaluated if the cached "active" status has crossed its `expires_at`.
    """
    global _status_cache, _status_cache_mtime
    now = int(time.time())
    current_mtime = _license_file_mtime()
    cached = _status_cache
    if cached is not None and current_mtime == _status_cache_mtime:
        if cached.state != "active" or (cached.expires_at and cached.expires_at >= now):
            return cached

    data = _load()
    if not data or not data.get("token"):
        s = LicenseStatus(state="unactivated")
    else:
        exp = data.get("expires_at") or _parse_exp(data["token"])
        if not exp or exp < now:
            s = LicenseStatus(
                state="expired",
                license_key=data.get("license_key"),
                expires_at=exp,
            )
        else:
            s = LicenseStatus(
                state="active",
                license_key=data.get("license_key"),
                expires_at=exp,
            )
    _status_cache = s
    _status_cache_mtime = current_mtime
    return s


def activate(license_key: str, server_url: str = DEFAULT_SERVER_URL) -> LicenseStatus:
    """Exchange a license key for an offline token via the license server."""
    machine_id = get_machine_id()
    endpoint = f"{server_url.rstrip('/')}/activate"
    try:
        r = requests.post(
            endpoint,
            json={"license_key": license_key.strip(), "machine_id": machine_id},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as e:
        _log_network(endpoint, "license_activate", "offline", str(e)[:120])
        return LicenseStatus(state="network_error", detail=str(e))
    _log_network(endpoint, "license_activate",
                 "ok" if r.ok else "error", f"HTTP {r.status_code}")

    if r.status_code == 404:
        return LicenseStatus(state="unactivated", detail="unknown_license_key")
    if r.status_code == 409:
        return LicenseStatus(state="unactivated", detail="activation_limit_reached")
    if r.status_code == 403:
        return LicenseStatus(state="revoked", detail=_safe_detail(r, "revoked"))
    if not r.ok:
        return LicenseStatus(state="network_error", detail=f"http_{r.status_code}")

    body = _safe_json(r)
    if not body or "token" not in body or "expires_at" not in body:
        # Malformed 200 (proxy mid-deploy, HTML error page) — don't raise
        # in Settings UI; surface a clean network error instead.
        return LicenseStatus(
            state="network_error",
            detail="server_returned_malformed_response",
        )
    data = _load() or {}
    data.update({
        "license_key": license_key.strip(),
        "machine_id": machine_id,
        "token": body["token"],
        "expires_at": int(body["expires_at"]),
        "last_check": int(time.time()),
    })
    _save(data)
    return LicenseStatus(
        state="active",
        license_key=license_key.strip(),
        expires_at=int(body["expires_at"]),
    )


def revalidate(server_url: str = DEFAULT_SERVER_URL) -> LicenseStatus:
    """Ask the server for a fresh token. Used after the local one nears expiry
    or to confirm a license hasn't been revoked. Network required."""
    data = _load()
    if not data or not data.get("token"):
        return LicenseStatus(state="unactivated")

    endpoint = f"{server_url.rstrip('/')}/revalidate"
    try:
        r = requests.post(
            endpoint,
            json={"token": data["token"]},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as e:
        _log_network(endpoint, "license_revalidate", "offline", str(e)[:120])
        return LicenseStatus(
            state="network_error",
            license_key=data.get("license_key"),
            expires_at=data.get("expires_at"),
            detail=str(e),
        )
    _log_network(endpoint, "license_revalidate",
                 "ok" if r.ok else "error", f"HTTP {r.status_code}")

    if r.status_code == 401:
        # Token rejected — could be tampering or just expired past grace.
        return LicenseStatus(state="expired", license_key=data.get("license_key"))
    if r.status_code == 403:
        # License revoked server-side — burn the local file so we don't loop.
        data.pop("token", None)
        data.pop("expires_at", None)
        _save(data)
        return LicenseStatus(state="revoked", license_key=data.get("license_key"))
    if not r.ok:
        return LicenseStatus(state="network_error", detail=f"http_{r.status_code}")

    body = _safe_json(r)
    if not body or "token" not in body or "expires_at" not in body:
        return LicenseStatus(
            state="network_error",
            license_key=data.get("license_key"),
            expires_at=data.get("expires_at"),
            detail="server_returned_malformed_response",
        )
    data["token"] = body["token"]
    data["expires_at"] = int(body["expires_at"])
    data["last_check"] = int(time.time())
    _save(data)
    return LicenseStatus(
        state="active",
        license_key=data.get("license_key"),
        expires_at=int(body["expires_at"]),
    )


def should_revalidate() -> bool:
    """True if the local token is within REVALIDATE_AFTER_DAYS of expiry.

    Background worker calls this periodically; UI shouldn't have to think
    about it.
    """
    s = status()
    if s.state != "active" or s.expires_at is None:
        return False
    days_left = (s.expires_at - int(time.time())) / 86400
    return days_left < (30 - REVALIDATE_AFTER_DAYS)


def deactivate() -> None:
    """Local-only: forget the token but keep machine_id stable. The
    activation record on the server remains; the user can re-activate later."""
    data = _load() or {}
    for k in ("token", "expires_at", "last_check", "license_key"):
        data.pop(k, None)
    _save(data)
