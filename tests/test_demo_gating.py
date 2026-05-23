"""Tests for demo-mode gating.

Covers:
  - `ui_pkg.state.is_demo()` reads license_client.status() correctly across
    unactivated / active / expired / revoked states.
  - `notify_license_changed()` fires all registered observers (and survives a
    raising observer without breaking the rest).
  - Mutating tools in `function_calling.make_registry()` refuse in demo mode
    and pass through when licensed.
"""
import base64
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="noteminds-demogate-"))
os.environ["NOTEMINDS_DATA_DIR"] = str(_TMP)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import license_client  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_license_file(tmp_path, monkeypatch):
    monkeypatch.setattr(license_client, "LICENSE_FILE", tmp_path / "license.json")
    yield


def _token(exp_offset_seconds: int) -> str:
    payload = {"exp": int(time.time()) + exp_offset_seconds}
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=").decode()
    return f"{body}.sig"


def _write_license(path: Path, *, active: bool):
    offset = 86400 * 10 if active else -3600
    path.write_text(json.dumps({
        "license_key": "LS-TEST-0000-0000-0000",
        "machine_id": "abc",
        "token": _token(offset),
        "expires_at": int(time.time()) + offset,
    }), encoding="utf-8")


# ── is_demo() across license states ──────────────────────────────────────────

def test_is_demo_true_when_unactivated():
    # NiceGUI imports break under headless test — only import the state
    # module's pure-logic surface, not the full ui_pkg.
    from ui_pkg import state as _shared
    assert _shared.is_demo() is True


def test_is_demo_false_when_active(tmp_path):
    from ui_pkg import state as _shared
    _write_license(license_client.LICENSE_FILE, active=True)
    assert _shared.is_demo() is False


def test_is_demo_true_when_expired(tmp_path):
    from ui_pkg import state as _shared
    _write_license(license_client.LICENSE_FILE, active=False)
    assert _shared.is_demo() is True


# ── observer wiring ──────────────────────────────────────────────────────────

def test_notify_fires_all_observers():
    from ui_pkg import state as _shared
    _shared._license_observers.clear()
    calls = []
    _shared.register_license_observer(lambda: calls.append("a"))
    _shared.register_license_observer(lambda: calls.append("b"))
    _shared.notify_license_changed()
    assert calls == ["a", "b"]


def test_notify_swallows_raising_observer():
    from ui_pkg import state as _shared
    _shared._license_observers.clear()
    calls = []
    def _boom():
        raise RuntimeError("kaboom")
    _shared.register_license_observer(_boom)
    _shared.register_license_observer(lambda: calls.append("ok"))
    _shared.notify_license_changed()  # must not raise
    assert calls == ["ok"]


def test_register_deduplicates_same_callable():
    from ui_pkg import state as _shared
    _shared._license_observers.clear()
    fn = lambda: None
    _shared.register_license_observer(fn)
    _shared.register_license_observer(fn)
    assert _shared._license_observers.count(fn) == 1


# ── mutating tools refuse in demo ────────────────────────────────────────────

def test_create_task_refused_in_demo(tmp_path):
    from function_calling import make_registry
    reg = make_registry(vector_store=MagicMock(), note_pipeline=MagicMock())
    out = reg["create_task"](title="x", description="y")
    assert isinstance(out, str)
    assert "Demo mode" in out
    assert "activate" in out.lower()


def test_create_task_passes_through_when_active(tmp_path, monkeypatch):
    _write_license(license_client.LICENSE_FILE, active=True)
    from function_calling import make_registry
    # Replace the underlying impl so we observe pass-through without touching
    # disk / repositories.
    import function_calling as fc
    sentinel = {"called": False}
    def _fake_create_task(**kwargs):
        sentinel["called"] = True
        return "ok"
    monkeypatch.setattr(fc, "create_task", lambda **kw: _fake_create_task(**kw))
    reg = make_registry(vector_store=MagicMock(), note_pipeline=MagicMock())
    out = reg["create_task"](title="x", description="y")
    assert sentinel["called"] is True
    assert out == "ok"


def test_readonly_tools_not_gated(tmp_path):
    """search_notes / list_tasks etc. must work in demo so the user can feel
    the product on the sample data."""
    from function_calling import make_registry
    reg = make_registry(vector_store=MagicMock(), note_pipeline=MagicMock())
    # The gated tools wrap with _demo_gate; read-only ones do not.
    assert reg["create_task"].__name__.endswith("_gated")
    assert reg["organize_note"].__name__.endswith("_gated")
    assert reg["create_event"].__name__.endswith("_gated")
    assert reg["create_goal"].__name__.endswith("_gated")
    assert not reg["search_notes"].__name__.endswith("_gated")
    assert not reg["list_tasks"].__name__.endswith("_gated")
    assert not reg["get_schedule"].__name__.endswith("_gated")
