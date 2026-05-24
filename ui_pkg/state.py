"""
Process-wide UI state and one-time backend initialization.

Tabs share mutable singletons (agent, vector store, deck) by importing this
module and reading attributes — `state._vector_store`, not
`from ui_pkg.state import _vector_store`. The latter would snapshot the value
at import time, before `init_backend()` runs.

The two `_*_state` dicts are different: they're mutated in place, so importing
the dict reference works fine.
"""
from typing import Optional

import config
import json
import license_client
import model_manager
import note_pipeline
import spaced_repetition as srs
import voice_manager
from agent import MnemoAgent
from function_calling import make_registry
from vector_store import NoteVectorStore
from user_memory import UserFactsStore


# ── Singletons (filled by init_backend) ──────────────────────────────────────

_agent: Optional[MnemoAgent] = None
_vector_store: Optional[NoteVectorStore] = None
_deck: Optional[srs.CardDeck] = None
_user_facts: Optional[UserFactsStore] = None


# ── Startup progress (read by splash page) ───────────────────────────────────
# Mutated in place by init_backend(); the splash page polls get_init_state()
# every ~300ms via a NiceGUI timer and reloads itself when done becomes True.
# A non-None error puts the splash into an actionable error state with a
# Restart button — we never crash silently into a half-rendered main UI.

_init_state = {
    "label": "Starting NoteMinds…",
    "progress": 0,           # 0-100, for the linear progress bar
    "phase": "starting",     # machine-readable: starting | loading_model |
                             # loading_vectors | loading_agent | ready | error
    "error": None,           # str shown in splash if init failed
    "done": False,           # set True only after every step succeeds
}


def get_init_state() -> dict:
    """Snapshot of init progress for the splash page. Returns a copy so
    the caller can't mutate the live dict accidentally."""
    return dict(_init_state)


def _set_init(label: str, progress: int, phase: str | None = None) -> None:
    _init_state["label"] = label
    _init_state["progress"] = progress
    if phase is not None:
        _init_state["phase"] = phase

# Hook registered by the Graph tab once built so other tabs (Add Note, Import,
# Delete) can request a rebuild after they mutate the vector store.
# Stays None until the Graph tab has been built at least once.
# The Graph tab writes it via `state._GRAPH_REBUILD_HOOK = fn`; other tabs
# read it as `state._GRAPH_REBUILD_HOOK` (live attribute lookup).
_GRAPH_REBUILD_HOOK = None

# Lightweight sibling of _GRAPH_REBUILD_HOOK: re-reads graph.json from disk
# and re-renders the Cytoscape canvas WITHOUT recomputing edges. Used by code
# paths where note_pipeline.process_note already patched graph.json
# incrementally (so the rebuild work would be wasted). Callers should still
# fall back to _GRAPH_REBUILD_HOOK when the cache is missing or when they did
# something the incremental update doesn't cover (delete, recategorize, etc.).
_GRAPH_RERENDER_HOOK = None

# Shared between FastAPI routes and the UI poller — dicts so the same
# reference can be imported by name and still see mutations.
_graph_click_state: dict = {"last_id": None, "version": 0}
_voice_command_state: dict = {"transcript": "", "command": "", "version": 0}

# Set by app.py once the sidebar is built. Lets the onboarding CTAs and the
# Settings "Re-show welcome tour" button switch tabs without holding a
# reference to the local `tabs` element.
_activate_tab = None


# ── License / demo gating ────────────────────────────────────────────────────
#
# Demo mode is the default state until the user activates a license. Gated
# tabs (Add Note, Import, Photo, Quick Capture, chat write-tools) call
# `is_demo()` at build time and `register_license_observer()` so they can
# re-render when the Settings → Account flow activates or deactivates.

_license_observers: list = []


def is_demo() -> bool:
    """True when no active license — gated mutations should be disabled."""
    return not license_client.status().is_active


def register_license_observer(fn) -> None:
    """Tabs register a no-arg callback that rebuilds their UI when license
    state changes. Safe to call multiple times — duplicates are filtered."""
    if fn not in _license_observers:
        _license_observers.append(fn)


def notify_license_changed() -> None:
    """Settings calls this after activate / deactivate / revalidate so gated
    tabs re-render. Observer failures are swallowed — one broken tab must not
    break the rest."""
    import sys as _sys
    for fn in list(_license_observers):
        try:
            fn()
        except Exception as e:
            print(f"license observer failed: {e}", file=_sys.stderr)


# ── Helpers ──────────────────────────────────────────────────────────────────

def model_generate(messages, tools=None, images=None, max_new_tokens=None,
                   temperature=None, grammar=None):
    return model_manager.generate(
        messages, tools=tools, images=images, max_new_tokens=max_new_tokens,
        temperature=temperature, grammar=grammar,
    )


# ── Backend initialization ──────────────────────────────────────────────────

def init_backend() -> None:
    """Load model, vector store, deck, agent. Called once at startup.

    Runs in a background thread (see app.py's on_startup hook) so the splash
    page can render immediately while heavy work — Phi load (~10-30s on GPU,
    minutes on CPU), embedding model, vector store warm-up — happens off the
    event loop. Updates `_init_state` at every phase; any exception is
    captured into `_init_state['error']` so the splash can show it instead of
    leaving the user staring at a frozen progress bar.
    """
    global _agent, _vector_store, _deck, _user_facts

    print("\n=== NoteMinds (NiceGUI) starting up ===")
    try:
        _set_init("Loading voice preferences…", 3, phase="starting")
        voice_manager.load_persisted_voice()

        _set_init("Loading language model… (first run may take a minute)",
                  10, phase="loading_model")
        model_manager.load()

        _set_init("Loading embedding model…", 55, phase="loading_vectors")
        print("Loading embedding model (all-MiniLM-L6-v2)...")
        _vector_store = NoteVectorStore()

        # Run any pending schema migrations before downstream code reads
        # rows. Idempotent — rows already at SCHEMA_VERSION are skipped.
        # Run in a thread with a hard cap so a slow Chroma backfill can't
        # block app boot indefinitely; if it doesn't finish, the user can
        # re-run it manually via `python migrations.py`.
        import threading
        import migrations
        _set_init("Migrating notes…", 65)
        print("Running schema migrations (max 30s)...", flush=True)
        _mig_result = {}

        def _run_mig():
            try:
                _mig_result["ok"] = migrations.run_all(_vector_store)
            except Exception as e:
                _mig_result["err"] = str(e)

        t = threading.Thread(target=_run_mig, daemon=True)
        t.start()
        t.join(timeout=30)
        if t.is_alive():
            print("WARNING: migrations did not finish in 30s — skipping. "
                  "Run `python migrations.py` manually if upgrading from "
                  "v0.1.x.", flush=True)
        elif "err" in _mig_result:
            print(f"WARNING: migrations failed ({_mig_result['err']}). "
                  "App will continue.", flush=True)
        else:
            print(f"Migrations done: {_mig_result.get('ok')}", flush=True)

        _set_init("Loading study deck…", 70)
        _deck = srs.CardDeck()

        _set_init("Loading user facts…", 78)
        # Reuses NoteVectorStore's client + embedder so MiniLM isn't loaded twice.
        _user_facts = UserFactsStore(
            chroma_client=_vector_store.client,
            embedder=_vector_store.embedder,
        )

        if _vector_store.notes_col.count() == 0 and config.SAMPLE_NOTES_FILE.exists():
            _set_init("Loading sample notes…", 85)
            try:
                print("Loading sample notes for demo...")
                notes = json.loads(config.SAMPLE_NOTES_FILE.read_text(encoding="utf-8"))
                _vector_store.load_sample_notes(notes)
            except Exception as e:
                # Non-fatal: app works without the demo notes.
                print(f"WARNING: Could not load sample notes ({e}).")

        _set_init("Initializing assistant…", 92, phase="loading_agent")
        note_pipeline_wrapper = type("P", (), {"process_note": staticmethod(
            lambda raw, source="ui": note_pipeline.process_note(
                raw, source=source, model_generate=model_generate, vector_store=None
            )
        )})()
        registry = make_registry(
            vector_store=_vector_store,
            model_generate=model_generate,
            note_pipeline=note_pipeline_wrapper,
        )
        _agent = MnemoAgent(
            vector_store=_vector_store,
            function_registry=registry,
            user_facts=_user_facts,
        )

        _set_init("Ready", 100, phase="ready")
        _init_state["done"] = True
        print("\nNoteMinds ready.\n")
    except Exception as e:
        import sys as _sys
        import traceback
        _init_state["phase"] = "error"
        _init_state["error"] = str(e) or e.__class__.__name__
        # Distinct stderr marker so launcher.py can spot the failure in
        # server.log and surface it instead of waiting out STARTUP_TIMEOUT_S.
        print(f"\n[noteminds] INIT_FAILED: {e}", file=_sys.stderr)
        traceback.print_exc(file=_sys.stderr)
        traceback.print_exception(type(e), e, e.__traceback__)
