"""Unit tests for license_client.

Isolates DATA_DIR per-test so the user's real ~/.noteminds/license.json is
never touched. Network is fully mocked — no test hits the real server.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="noteminds-licclient-"))
os.environ["NOTEMINDS_DATA_DIR"] = str(_TMP)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Import AFTER env var is set so config.DATA_DIR points at the tmp dir.
import license_client  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_license_file(tmp_path, monkeypatch):
    """Each test gets its own license.json so state never leaks across tests."""
    f = tmp_path / "license.json"
    monkeypatch.setattr(license_client, "LICENSE_FILE", f)
    yield


def _ok_response(json_body: dict, status_code: int = 200):
    m = MagicMock()
    m.status_code = status_code
    m.ok = 200 <= status_code < 300
    m.json.return_value = json_body
    return m


def _make_token(exp_offset_seconds: int) -> str:
    """Build a token body with the given exp (signature is arbitrary — client
    doesn't verify locally)."""
    import base64
    payload = {"lic": "X", "mid": "Y", "iat": 0, "exp": int(time.time()) + exp_offset_seconds}
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=").decode()
    return f"{body}.deadbeef"


def test_status_unactivated_when_no_file():
    assert license_client.status().state == "unactivated"


def test_machine_id_stable():
    m1 = license_client.get_machine_id()
    m2 = license_client.get_machine_id()
    assert m1 == m2
    assert len(m1) == 32  # uuid4().hex


def test_activate_happy_path():
    token = _make_token(30 * 86400)
    fake = _ok_response({"status": "ok", "token": token, "expires_at": int(time.time()) + 30 * 86400})
    with patch("license_client.requests.post", return_value=fake) as p:
        result = license_client.activate("LS-KEY-12345678", server_url="http://x")
    assert result.state == "active"
    assert result.license_key == "LS-KEY-12345678"
    # Verify it was persisted
    data = json.loads(license_client.LICENSE_FILE.read_text())
    assert data["token"] == token
    assert data["license_key"] == "LS-KEY-12345678"
    # And that we called the right URL
    assert p.call_args[0][0].endswith("/activate")


def test_activate_unknown_key():
    fake = _ok_response({"detail": "unknown_license_key"}, status_code=404)
    with patch("license_client.requests.post", return_value=fake):
        result = license_client.activate("bad-key", server_url="http://x")
    assert result.state == "unactivated"
    assert result.detail == "unknown_license_key"


def test_activate_limit_reached():
    fake = _ok_response({"detail": "activation_limit_reached"}, status_code=409)
    with patch("license_client.requests.post", return_value=fake):
        result = license_client.activate("key-12345678", server_url="http://x")
    assert result.state == "unactivated"
    assert result.detail == "activation_limit_reached"


def test_activate_network_error():
    import requests as _req
    with patch("license_client.requests.post", side_effect=_req.ConnectionError("boom")):
        result = license_client.activate("key-12345678", server_url="http://x")
    assert result.state == "network_error"


def test_status_expired():
    """Token whose exp is in the past should report expired without network."""
    token = _make_token(-3600)
    license_client.LICENSE_FILE.write_text(json.dumps({
        "license_key": "K",
        "machine_id": "M",
        "token": token,
        "expires_at": int(time.time()) - 3600,
    }))
    s = license_client.status()
    assert s.state == "expired"


def test_status_active():
    token = _make_token(10 * 86400)
    license_client.LICENSE_FILE.write_text(json.dumps({
        "license_key": "K",
        "machine_id": "M",
        "token": token,
        "expires_at": int(time.time()) + 10 * 86400,
    }))
    assert license_client.status().state == "active"


def test_revalidate_refreshes_token():
    old_token = _make_token(1 * 86400)
    license_client.LICENSE_FILE.write_text(json.dumps({
        "license_key": "K",
        "machine_id": "M",
        "token": old_token,
        "expires_at": int(time.time()) + 1 * 86400,
    }))
    new_token = _make_token(30 * 86400)
    fake = _ok_response({"status": "ok", "token": new_token, "expires_at": int(time.time()) + 30 * 86400})
    with patch("license_client.requests.post", return_value=fake):
        result = license_client.revalidate(server_url="http://x")
    assert result.state == "active"
    data = json.loads(license_client.LICENSE_FILE.read_text())
    assert data["token"] == new_token


def test_revalidate_revoked_burns_token():
    token = _make_token(10 * 86400)
    license_client.LICENSE_FILE.write_text(json.dumps({
        "license_key": "K",
        "machine_id": "M",
        "token": token,
        "expires_at": int(time.time()) + 10 * 86400,
    }))
    fake = _ok_response({"detail": "license_revoked"}, status_code=403)
    with patch("license_client.requests.post", return_value=fake):
        result = license_client.revalidate(server_url="http://x")
    assert result.state == "revoked"
    data = json.loads(license_client.LICENSE_FILE.read_text())
    assert "token" not in data  # burned


def test_should_revalidate_when_near_expiry():
    # 3 days left — under the 5-day threshold
    license_client.LICENSE_FILE.write_text(json.dumps({
        "token": _make_token(3 * 86400),
        "expires_at": int(time.time()) + 3 * 86400,
    }))
    assert license_client.should_revalidate() is True


def test_should_revalidate_false_when_fresh():
    license_client.LICENSE_FILE.write_text(json.dumps({
        "token": _make_token(20 * 86400),
        "expires_at": int(time.time()) + 20 * 86400,
    }))
    assert license_client.should_revalidate() is False


def test_deactivate_keeps_machine_id():
    license_client.get_machine_id()  # establish one
    mid_before = json.loads(license_client.LICENSE_FILE.read_text())["machine_id"]
    license_client.LICENSE_FILE.write_text(json.dumps({
        "machine_id": mid_before,
        "license_key": "K",
        "token": _make_token(10 * 86400),
        "expires_at": int(time.time()) + 10 * 86400,
    }))
    license_client.deactivate()
    data = json.loads(license_client.LICENSE_FILE.read_text())
    assert data["machine_id"] == mid_before
    assert "token" not in data
    assert "license_key" not in data
