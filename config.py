import json
import os
import sys
from pathlib import Path

# ── Release metadata ─────────────────────────────────────────────────────────
# Single source of truth for the user-visible version string. Bump here when
# tagging a release; UI (Settings → About) and any future installer/landing
# integrations read this constant. License is FSL-1.1-ALv2 (auto-Apache 2.0
# after 2 years) — see https://noteminds.app/license.
VERSION = "0.2.1"
LICENSE_NAME = "FSL-1.1-ALv2"

# ── Filesystem layout ────────────────────────────────────────────────────────
# APP_DIR is where the code/static assets live (read-only when frozen by
# PyInstaller). DATA_DIR is where everything the user mutates lives — vector
# store, JSON files, downloaded models, uploads, preferences.
#
# In a frozen build APP_DIR points to sys._MEIPASS (the temp extraction dir
# for --onefile, or the install dir for --onedir). Writing there is unsafe,
# so all user data must go through DATA_DIR.

if getattr(sys, "frozen", False):
    APP_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    APP_DIR = Path(__file__).parent

# Override for tests / portable installs.
DATA_DIR = Path(os.environ.get("NOTEMINDS_DATA_DIR",
                               str(Path.home() / ".noteminds")))
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Back-compat alias. New code should use APP_DIR (for bundled assets) or
# DATA_DIR (for user data) explicitly. BASE_DIR remains as APP_DIR so any
# straggling read-only access still works.
BASE_DIR = APP_DIR


def atomic_write_text(path, text: str, *, encoding: str = "utf-8") -> None:
    """Write `text` to `path` atomically. Avoids truncating user data on a
    crash mid-write: writes to a sibling `.tmp` file first, then uses
    `os.replace` which is atomic on Windows + POSIX."""
    p = Path(path)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(text, encoding=encoding)
    os.replace(tmp, p)

# ── Model registry ────────────────────────────────────────────────────────────
# Models that NoteMinds ships with. All are ungated on Hugging Face so the
# first-run downloader doesn't need an account/token. Q4_K_M chosen as the
# best size/quality tradeoff for 6 GB VRAM laptops (our minimum target).
#
# Schema:
#   display_name   - shown in settings dropdown
#   gguf_repo      - HF repo containing the GGUF
#   gguf_filename  - exact filename in that repo
#   chat_format    - llama-cpp-python chat_format identifier
#   mmproj_*       - vision projector; None disables vision for this model
#   vram_gb_min    - minimum free VRAM to load comfortably
#   context_size   - n_ctx passed to Llama()
#   description    - one-line UX hint
#
# To add a model: append an entry here and re-run. No other file changes needed.

MODEL_REGISTRY = {
    "microsoft/Phi-3.5-mini-instruct": {
        "display_name": "Phi-3.5-mini (3.8B)",
        "gguf_repo": "bartowski/Phi-3.5-mini-instruct-GGUF",
        "gguf_filename": "Phi-3.5-mini-instruct-Q4_K_M.gguf",
        "chat_format": "chatml",
        "mmproj_repo": None,
        "mmproj_filename": None,
        "vram_gb_min": 4,
        "context_size": 8192,
        "description": "Default. Fast, strong function calling. Best for English.",
    },
    "Qwen/Qwen2.5-3B-Instruct": {
        "display_name": "Qwen2.5-3B Instruct",
        "gguf_repo": "bartowski/Qwen2.5-3B-Instruct-GGUF",
        "gguf_filename": "Qwen2.5-3B-Instruct-Q4_K_M.gguf",
        "chat_format": "chatml",
        "mmproj_repo": None,
        "mmproj_filename": None,
        "vram_gb_min": 4,
        "context_size": 8192,
        "description": "Better multilingual (RU, ZH, JP, ES). Tool calling supported.",
    },
}

DEFAULT_MODEL_ID = "microsoft/Phi-3.5-mini-instruct"

# Active-model preference is stored OUTSIDE the repo, in the user's home
# directory, so reinstalling/updating NoteMinds doesn't reset it and so the
# project tree stays clean.
USER_DATA_DIR = DATA_DIR  # back-compat alias
PREFERENCES_FILE = DATA_DIR / "preferences.json"


def _read_preferences() -> dict:
    try:
        return json.loads(PREFERENCES_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def _write_preferences(prefs: dict) -> None:
    USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
    PREFERENCES_FILE.write_text(
        json.dumps(prefs, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def get_active_model_id() -> str:
    """Return the user's selected model id, or DEFAULT if unset / unknown.

    Self-heals if the stored id was removed from MODEL_REGISTRY between
    releases — we'd rather fall back to a working default than crash on load.
    """
    prefs = _read_preferences()
    candidate = prefs.get("active_model_id", DEFAULT_MODEL_ID)
    if candidate not in MODEL_REGISTRY:
        return DEFAULT_MODEL_ID
    return candidate


def set_active_model_id(model_id: str) -> None:
    if model_id not in MODEL_REGISTRY:
        raise ValueError(f"Unknown model id: {model_id!r}")
    prefs = _read_preferences()
    prefs["active_model_id"] = model_id
    _write_preferences(prefs)


def get_active_model() -> dict:
    """Return the registry entry for the active model, augmented with `id`."""
    mid = get_active_model_id()
    entry = dict(MODEL_REGISTRY[mid])
    entry["id"] = mid
    return entry


# Back-compat alias for older code that read config.LOCAL_MODEL_ID directly.
# Kept as a property-ish lazy via __getattr__ would be cleaner, but a module
# function is the simplest portable option in Python <3.7-safe code.
LOCAL_MODEL_ID = DEFAULT_MODEL_ID  # used only as a hint; runtime reads get_active_model()

QUANTIZATION = "int4"  # "int4", "int8", or "bf16"
MAX_NEW_TOKENS = 1024
TEMPERATURE = 0.7
TOP_P = 0.9

# ── Writable storage (DATA_DIR) ──────────────────────────────────────────────
# Everything the user mutates lives under ~/.noteminds. Safe to wipe — only
# user data, never code. Filenames preserved for back-compat with existing
# installations; migration of pre-refactor in-repo files happens on first boot
# (see _migrate_legacy_data_files below).

CHROMA_PERSIST_DIR = str(DATA_DIR / "chroma_db")
TASKS_FILE = str(DATA_DIR / "tasks.json")
CONTACTS_FILE = str(DATA_DIR / "contacts.json")
SCHEDULE_FILE = str(DATA_DIR / "schedule.json")
SRS_CARDS_FILE = str(DATA_DIR / "srs_cards.json")
QUIZ_LOG_FILE = str(DATA_DIR / "quiz_log.json")
PRIVACY_LOG_FILE = str(DATA_DIR / "privacy_log.json")
CHAT_HISTORY_FILE = str(DATA_DIR / "chat_history.json")
VOICE_SETTINGS_FILE = str(DATA_DIR / "voice_settings.json")
GRAPH_CACHE_FILE = str(DATA_DIR / "graph.json")
EDGES_FILE = str(DATA_DIR / "edges.json")
GOALS_FILE = str(DATA_DIR / "goals.json")
RERANK_PREFS_FILE = str(DATA_DIR / "rerank_prefs.json")
UPLOADS_DIR = DATA_DIR / "uploads"
MODELS_DIR = DATA_DIR / "models"

EMBEDDING_MODEL = "all-MiniLM-L6-v2"

# ── Bundled (read-only) assets ───────────────────────────────────────────────
DEMO_DATA_DIR = APP_DIR / "demo_data"
SAMPLE_NOTES_FILE = DEMO_DATA_DIR / "sample_notes.json"
SAMPLE_IMAGES_DIR = DEMO_DATA_DIR / "sample_images"
STATIC_DIR = APP_DIR / "static"


def _migrate_legacy_data_files() -> None:
    """One-time move of pre-refactor files from APP_DIR root into DATA_DIR.

    Earlier versions wrote JSON state next to the source files. After the
    PyInstaller refactor the canonical home is ~/.noteminds. On first boot
    we move what's there so users don't lose data when they upgrade.
    Skipped entirely under PyInstaller (APP_DIR is read-only)."""
    if getattr(sys, "frozen", False):
        return
    legacy_names = [
        "tasks.json", "contacts.json", "schedule.json", "srs_cards.json",
        "quiz_log.json", "privacy_log.json", "chat_history.json",
        "voice_settings.json", "graph.json", "edges.json", "goals.json",
        "rerank_prefs.json",
    ]
    for name in legacy_names:
        src = APP_DIR / name
        dst = DATA_DIR / name
        if src.exists() and not dst.exists():
            try:
                src.replace(dst)
            except OSError:
                pass
    # chroma_db, models/, uploads/ — move whole dirs if present and absent
    # in DATA_DIR. Don't merge; first wins.
    for dirname in ("chroma_db", "models", "uploads"):
        src = APP_DIR / dirname
        dst = DATA_DIR / dirname
        if src.exists() and src.is_dir() and not dst.exists():
            try:
                src.rename(dst)
            except OSError:
                pass


_migrate_legacy_data_files()
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)

NOTE_CATEGORIES = [
    "todo",        # general to-do items
    "urgent",      # time-sensitive, must do soon
    "shopping",    # grocery lists, items to buy
    "watchlist",   # movies, series, books, podcasts to consume
    "education",   # study notes, courses, learning material
    "meeting",     # scheduled meetings, calls, appointments
    "contact",     # people, phone numbers, emails
    "idea",        # creative ideas, projects, brainstorming
    "health",      # medical, fitness, diet, wellness
    "finance",     # money, budget, bills, expenses
    "travel",      # trip planning, packing lists, destinations
    "reminder",    # date-based reminders
    "event",       # calendar events with specific date/time
    "reference",   # general reference info, passwords, notes
]

# Human-readable labels for UI display
CATEGORY_LABELS = {
    "todo":       "✅ To-Do",
    "urgent":     "🔴 Urgent",
    "shopping":   "🛒 Shopping",
    "watchlist":  "🎬 Watchlist",
    "education":  "📚 Education",
    "meeting":    "🤝 Meeting",
    "contact":    "👤 Contact",
    "idea":       "💡 Idea",
    "health":     "💊 Health",
    "finance":    "💰 Finance",
    "travel":     "✈️ Travel",
    "reminder":   "🔔 Reminder",
    "event":      "📅 Event",
    "reference":  "📎 Reference",
}

PRIORITY_LEVELS = ["high", "medium", "low"]
