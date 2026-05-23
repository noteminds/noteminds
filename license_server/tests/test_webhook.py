"""Lemon Squeezy webhook tests.

Same DB-isolation trick as test_smoke — set env vars before importing the app.
"""
import hashlib
import hmac
import json
import os
import sys
import tempfile
from pathlib import Path

_TMP_DB = Path(tempfile.mkdtemp()) / "test_webhook.sqlite"
os.environ["NOTEMINDS_LICENSE_DB"] = str(_TMP_DB)
os.environ["NOTEMINDS_LICENSE_SECRET"] = "test-secret-do-not-ship"
os.environ["LEMON_WEBHOOK_SECRET"] = "lemon-test-secret"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from app import db
from app.main import app

client = TestClient(app)


def setup_module(_):
    db.init()


def _sign(body: bytes) -> str:
    return hmac.new(b"lemon-test-secret", body, hashlib.sha256).hexdigest()


def _license_key_created_payload(key: str, email: str, order_id: int = 9001) -> dict:
    return {
        "meta": {"event_name": "license_key_created"},
        "data": {
            "type": "license-keys",
            "id": "42",
            "attributes": {
                "key": key,
                "user_email": email,
                "order_id": order_id,
            },
        },
    }


def test_webhook_creates_license():
    payload = _license_key_created_payload("LS-KEY-AAAA-BBBB-CCCC", "buyer@example.com")
    body = json.dumps(payload).encode()
    r = client.post(
        "/webhook/lemon",
        content=body,
        headers={"X-Signature": _sign(body), "Content-Type": "application/json"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ok"

    with db.connect() as conn:
        row = conn.execute(
            "SELECT email, lemon_order_id FROM licenses WHERE license_key = ?",
            ("LS-KEY-AAAA-BBBB-CCCC",),
        ).fetchone()
    assert row is not None
    assert row["email"] == "buyer@example.com"
    assert row["lemon_order_id"] == "9001"


def test_webhook_idempotent():
    payload = _license_key_created_payload("LS-KEY-DUPLICATE", "dup@example.com")
    body = json.dumps(payload).encode()
    headers = {"X-Signature": _sign(body), "Content-Type": "application/json"}
    r1 = client.post("/webhook/lemon", content=body, headers=headers)
    r2 = client.post("/webhook/lemon", content=body, headers=headers)
    assert r1.status_code == 200
    assert r2.status_code == 200
    with db.connect() as conn:
        count = conn.execute(
            "SELECT COUNT(*) AS n FROM licenses WHERE license_key = ?",
            ("LS-KEY-DUPLICATE",),
        ).fetchone()["n"]
    assert count == 1


def test_webhook_bad_signature():
    payload = _license_key_created_payload("LS-KEY-BAD-SIG", "x@example.com")
    body = json.dumps(payload).encode()
    r = client.post(
        "/webhook/lemon",
        content=body,
        headers={"X-Signature": "deadbeef", "Content-Type": "application/json"},
    )
    assert r.status_code == 401


def test_webhook_missing_signature():
    body = b"{}"
    r = client.post("/webhook/lemon", content=body)
    assert r.status_code == 401


def test_webhook_ignored_event():
    payload = {
        "meta": {"event_name": "order_created"},
        "data": {"attributes": {}},
    }
    body = json.dumps(payload).encode()
    r = client.post(
        "/webhook/lemon",
        content=body,
        headers={"X-Signature": _sign(body), "Content-Type": "application/json"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "ignored"


def test_webhook_end_to_end_activates():
    """Full flow: webhook delivers key → client can activate with it."""
    payload = _license_key_created_payload("LS-KEY-E2E-12345678", "e2e@example.com")
    body = json.dumps(payload).encode()
    r = client.post(
        "/webhook/lemon",
        content=body,
        headers={"X-Signature": _sign(body), "Content-Type": "application/json"},
    )
    assert r.status_code == 200

    r2 = client.post(
        "/activate",
        json={"license_key": "LS-KEY-E2E-12345678", "machine_id": "e2e-machine-12345678"},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "ok"
