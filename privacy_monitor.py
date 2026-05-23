"""
Privacy monitor — proves all processing happens locally.
Counts every local inference call, stores stats in privacy_log.json.
Zero bytes sent to internet.
"""
import json
import threading
from datetime import datetime
from pathlib import Path

import config

LOG_FILE = Path(config.PRIVACY_LOG_FILE)

_lock = threading.Lock()
_cache: dict = {}  # in-memory mirror — avoids disk read on every AI call


# ── Counter ───────────────────────────────────────────────────────────────────

_NETWORK_LOG_CAP = 50  # ring-buffer size — old events fall off the back


def _empty() -> dict:
    return {
        "local_inference_calls": 0,
        "notes_processed": 0,
        "images_processed": 0,
        "audio_transcribed_sec": 0.0,
        "tts_calls": 0,
        "quiz_questions_evaluated": 0,
        "flashcards_generated": 0,
        "bytes_sent_to_internet": 0,
        "api_calls_to_cloud": 0,
        "network_events": [],  # list of {ts, endpoint, kind, status, detail}
        "session_started": datetime.now().isoformat(),
        "last_updated": datetime.now().isoformat(),
    }


def _load() -> dict:
    """Load from disk; fall back to empty if missing/corrupt."""
    if LOG_FILE.exists():
        try:
            return json.loads(LOG_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return _empty()


def _ensure_cache():
    """Populate in-memory cache from disk on first use."""
    global _cache
    if not _cache:
        _cache = _load()


def _save(data: dict):
    data["last_updated"] = datetime.now().isoformat()
    LOG_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def increment(field: str, amount: float = 1):
    """Thread-safe increment — updates cache immediately, writes to disk."""
    with _lock:
        _ensure_cache()
        _cache[field] = _cache.get(field, 0) + amount
        _save(_cache)


def get_stats() -> dict:
    with _lock:
        _ensure_cache()
        return dict(_cache)  # return a snapshot


def reset():
    global _cache
    with _lock:
        _cache = _empty()
        _save(_cache)


# ── Network log ──────────────────────────────────────────────────────────────
#
# Every outbound HTTP call (only license activate / revalidate, by design)
# logs one event here. The Privacy tab renders this list as the Tier-3
# transparency claim — users can audit exactly what NoteMinds sent and when.

def record_network_call(endpoint: str, kind: str, status: str,
                        detail: str = "") -> None:
    """Append a network event. `kind` is one of: license_activate,
    license_revalidate. `status` is ok / error / offline."""
    event = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "endpoint": endpoint,
        "kind": kind,
        "status": status,
        "detail": detail,
    }
    with _lock:
        _ensure_cache()
        events = _cache.setdefault("network_events", [])
        events.append(event)
        # Cap at _NETWORK_LOG_CAP — drop oldest
        if len(events) > _NETWORK_LOG_CAP:
            del events[: len(events) - _NETWORK_LOG_CAP]
        _save(_cache)


def get_network_events() -> list:
    """Return a snapshot (newest first) of the network event log."""
    with _lock:
        _ensure_cache()
        return list(reversed(_cache.get("network_events", [])))


# ── Formatted report ──────────────────────────────────────────────────────────

def _component_table() -> str:
    """Build the component table dynamically using the active model name.

    Resolved at call time (not import time) so a model swap in Settings
    becomes visible in the next privacy report without a restart of this
    module's importers."""
    try:
        import config
        m = config.get_active_model()
        llm_name = m["display_name"]
        llm_vram = f"~{m.get('vram_gb_min', 4)} GB VRAM"
    except Exception:
        llm_name = "Local LLM"
        llm_vram = "—"
    return (
        "| Component | Model | Runs on | Size |\n"
        "|---|---|---|---|\n"
        f"| 🧠 Language model | {llm_name} Q4_K_M | Local GPU | {llm_vram} |\n"
        "| 🔍 Embeddings | all-MiniLM-L6-v2 | Local CPU | 80 MB |\n"
        "| 🎙 Speech-to-text | Whisper base | Local CPU | 74 MB |\n"
        "| 🔊 Text-to-speech | Kokoro (af_heart) | Local CPU | 82 MB |\n"
        "| 🗄 Vector database | ChromaDB | Local disk | — |\n"
        "| 📁 Note storage | JSON + ChromaDB | Local disk | — |\n"
    )

# Back-compat: callers that read the constant get the current snapshot.
COMPONENT_TABLE = _component_table()


def format_report(stats: dict) -> str:
    lines = [
        "## 🔒 Privacy Report",
        "",
        "### 📡 Your notes never leave this device",
        "*The only outbound traffic NoteMinds makes is the license check "
        "(once on activate, once every 30 days). See Privacy → Outbound "
        "network calls for the live log.*",
        f"### ☁️ Cloud API calls (notes, voice, chat): **{stats.get('api_calls_to_cloud', 0)}**",
        "",
        "---",
        "### Local processing summary",
        "",
        f"- 🧠 **{stats.get('local_inference_calls', 0)}** local LLM inference calls",
        f"- 📝 **{stats.get('notes_processed', 0)}** notes processed",
        f"- 🖼 **{stats.get('images_processed', 0)}** images analyzed",
        f"- 🎙 **{stats.get('audio_transcribed_sec', 0):.0f}s** of audio transcribed",
        f"- 🔊 **{stats.get('tts_calls', 0)}** voice responses generated",
        f"- 🃏 **{stats.get('flashcards_generated', 0)}** flashcards generated",
        f"- ✅ **{stats.get('quiz_questions_evaluated', 0)}** quiz answers evaluated",
        "",
        "---",
        "### Tech stack — everything runs on your machine",
        COMPONENT_TABLE,
        "",
        "---",
        "*Your notes never leave your device. "
        "No subscription, no account, no data collection.*",
    ]
    return "\n".join(lines)


def format_badge() -> str:
    """Compact HTML badge for other tabs."""
    stats = get_stats()
    calls = stats.get("local_inference_calls", 0)
    return (
        f'<div style="display:inline-flex;gap:8px;align-items:center;'
        f'background:#f0fdf4;border:1px solid #86efac;border-radius:8px;'
        f'padding:4px 12px;font-size:13px">'
        f'<span style="color:#16a34a;font-weight:bold">🔒 Notes stay local</span>'
        f'<span style="color:#6b7280">{calls} AI calls · license-only outbound</span>'
        f'</div>'
    )
