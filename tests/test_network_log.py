"""Tests for privacy_monitor network log + license_client integration."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="noteminds-netlog-"))
os.environ["NOTEMINDS_DATA_DIR"] = str(_TMP)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import privacy_monitor  # noqa: E402
import license_client  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy_monitor, "LOG_FILE", tmp_path / "privacy_log.json")
    monkeypatch.setattr(privacy_monitor, "_cache", {})
    monkeypatch.setattr(license_client, "LICENSE_FILE", tmp_path / "license.json")
    yield


def test_record_and_read_event():
    privacy_monitor.record_network_call(
        "https://license.noteminds.app/activate",
        "license_activate", "ok", "HTTP 200",
    )
    events = privacy_monitor.get_network_events()
    assert len(events) == 1
    assert events[0]["kind"] == "license_activate"
    assert events[0]["status"] == "ok"
    assert "ts" in events[0]


def test_log_ring_buffer_cap(monkeypatch):
    monkeypatch.setattr(privacy_monitor, "_NETWORK_LOG_CAP", 5)
    for i in range(8):
        privacy_monitor.record_network_call(
            f"https://x/{i}", "license_revalidate", "ok",
        )
    events = privacy_monitor.get_network_events()
    assert len(events) == 5
    # Newest-first ordering — most recent should win
    assert events[0]["endpoint"] == "https://x/7"
    assert events[-1]["endpoint"] == "https://x/3"


def test_activate_logs_success():
    fake_response = MagicMock(
        status_code=200, ok=True,
        json=lambda: {"token": "body.sig", "expires_at": int(time.time()) + 86400 * 30},
    )
    with patch("license_client.requests.post", return_value=fake_response):
        license_client.activate("LS-TEST-KEY")
    events = privacy_monitor.get_network_events()
    assert len(events) == 1
    assert events[0]["kind"] == "license_activate"
    assert events[0]["status"] == "ok"
    assert "/activate" in events[0]["endpoint"]


def test_activate_logs_network_error():
    import requests
    with patch("license_client.requests.post",
               side_effect=requests.ConnectionError("nope")):
        license_client.activate("LS-TEST-KEY")
    events = privacy_monitor.get_network_events()
    assert len(events) == 1
    assert events[0]["status"] == "offline"
    assert events[0]["kind"] == "license_activate"


def test_revalidate_logs(monkeypatch, tmp_path):
    license_file = tmp_path / "license.json"
    license_file.write_text(json.dumps({
        "license_key": "LS-X", "machine_id": "m",
        "token": "body.sig", "expires_at": int(time.time()) + 1000,
    }), encoding="utf-8")
    monkeypatch.setattr(license_client, "LICENSE_FILE", license_file)

    fake = MagicMock(
        status_code=200, ok=True,
        json=lambda: {"token": "new.sig", "expires_at": int(time.time()) + 86400 * 30},
    )
    with patch("license_client.requests.post", return_value=fake):
        license_client.revalidate()
    events = privacy_monitor.get_network_events()
    assert len(events) == 1
    assert events[0]["kind"] == "license_revalidate"
    assert events[0]["status"] == "ok"


def test_empty_log_starts_empty():
    assert privacy_monitor.get_network_events() == []
