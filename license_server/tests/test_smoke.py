"""Smoke test for the license server happy path.

Run with:
    cd license_server
    pip install -r requirements.txt httpx pytest
    pytest tests/
"""
import os
import sys
import tempfile
from pathlib import Path

# Isolate the test DB so it doesn't clobber a dev one.
_TMP_DB = Path(tempfile.mkdtemp()) / "test_license.sqlite"
os.environ["NOTEMINDS_LICENSE_DB"] = str(_TMP_DB)
os.environ["NOTEMINDS_LICENSE_SECRET"] = "test-secret-do-not-ship"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from app import db
from app.main import app

client = TestClient(app)


def setup_module(_):
    db.init()
    with db.connect() as conn:
        # Main license — generous limit so unrelated tests don't interfere.
        conn.execute(
            "INSERT OR REPLACE INTO licenses (license_key, email, max_activations) "
            "VALUES (?, ?, ?)",
            ("test-key-12345678", "test@example.com", 10),
        )
        # Dedicated license for the activation-limit test, untouched by others.
        conn.execute(
            "INSERT OR REPLACE INTO licenses (license_key, email, max_activations) "
            "VALUES (?, ?, ?)",
            ("limit-key-12345678", "limit@example.com", 2),
        )


def test_healthz():
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_activate_happy_path():
    r = client.post("/activate", json={
        "license_key": "test-key-12345678",
        "machine_id": "machine-abc-12345678",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"
    assert "." in body["token"]


def test_activate_unknown_key():
    r = client.post("/activate", json={
        "license_key": "does-not-exist-1234",
        "machine_id": "machine-xyz-12345678",
    })
    assert r.status_code == 404


def test_activation_limit():
    for i in range(3):  # max_activations = 2, third unique machine should 409
        r = client.post("/activate", json={
            "license_key": "limit-key-12345678",
            "machine_id": f"limit-mid-{i}-{'x' * 8}",
        })
        if i < 2:
            assert r.status_code == 200, r.text
        else:
            assert r.status_code == 409, r.text


def test_revalidate_roundtrip():
    r = client.post("/activate", json={
        "license_key": "test-key-12345678",
        "machine_id": "reval-machine-12345678",
    })
    token = r.json()["token"]
    r2 = client.post("/revalidate", json={"token": token})
    assert r2.status_code == 200, r2.text
    assert "." in r2.json()["token"]


def test_revalidate_bad_token():
    r = client.post("/revalidate", json={"token": "garbage.token"})
    assert r.status_code == 401
