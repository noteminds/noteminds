"""
NoteMinds — NiceGUI UI entry point.

Thin shell: wires the 12 tabs (defined in ui_pkg/tabs/), the header,
sidebar, and lifecycle. Theme + state + routes + widgets live in ui_pkg/.
"""
import os

# ── Hugging Face offline lockdown ───────────────────────────────────────────
# CRITICAL for our privacy claim. By default, even with models fully cached
# locally, sentence-transformers and huggingface_hub send unauthenticated
# HEAD requests to huggingface.co on every load to:
#   - check for a newer model revision (ETag comparison)
#   - report a one-line "user-agent" usage ping
# Both show up in our privacy panel as outbound traffic — directly
# contradicting "Your notes never leave the device · the only outbound
# traffic is license verification." Brand-trust killer.
#
# These env vars MUST be set before any huggingface_hub / transformers /
# sentence_transformers import, because they're consulted at import time
# to wire up the offline transport. Setting them in app.py top is enough
# for both standalone (__main__) and frozen-launcher (runpy.run_module)
# invocations — env-var lookup happens lazily inside the libraries.
#
# First-run note: the installer is expected to ship with the embedding
# model already in ~/.cache/huggingface/hub/ (see setup_env.py /
# model_manager.py). If a user wipes the cache, this offline mode will
# surface a FileNotFoundError that init_backend reports to the splash.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_DATASETS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"

import asyncio
import json
from pathlib import Path
from typing import Optional

# ── platform.uname() WMI hang workaround ────────────────────────────────────
# Python 3.12 reimplemented platform.win32_ver() to query WMI. On systems
# where the WMI service is slow or broken (corporate Group Policy, antivirus
# interference, broken winmgmt) any code path that calls platform.machine()
# / platform.uname() / platform.win32_ver() hangs indefinitely. This bites:
#   - pywebview's winforms backend on import (launcher process)
#   - transformers / huggingface_hub's user-agent builder
#   - chromadb's telemetry probe (we disable it but the import path runs)
#   - hardware.py's GPU detection helpers
# Pre-populating platform._uname_cache makes platform.uname() return the
# cached tuple without ever touching WMI. Architecture is read from
# struct.calcsize (no syscall). MUST happen before any heavy imports.
if os.name == "nt":
    import platform as _platform
    import struct as _struct
    if getattr(_platform, "_uname_cache", None) is None:
        _arch = "AMD64" if _struct.calcsize("P") * 8 == 64 else "x86"
        _platform._uname_cache = _platform.uname_result(
            system="Windows",
            node=os.environ.get("COMPUTERNAME", ""),
            release="10", version="10.0", machine=_arch,
        )

# Harden the Edge WebView2 runtime BEFORE NiceGUI / pywebview spawn it.
# WebView2 is Chromium under the hood and inherits Edge's anonymous
# "crash + perf" diagnostics by default. Disabling them keeps NoteMinds
# honest to its "license-only outbound" promise without depending on
# the user's Windows privacy settings. These flags affect ONLY the
# embedded webview; pywebview reads the env var when it launches.
#   - msEdgeTelemetry         : Microsoft diagnostic upload
#   - domain-reliability      : Google-style domain availability beacons
#   - no-pings                : suppress <a ping> hyperlink-auditing pings
os.environ.setdefault(
    "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS",
    "--disable-features=msEdgeTelemetry "
    "--disable-domain-reliability "
    "--no-pings",
)

from nicegui import ui, app as ng_app

import config
import license_client
import note_pipeline
import privacy_monitor
import ui_pkg.routes  # noqa: F401 — registers /_nm/* FastAPI routes as a side effect
from ui_pkg import state as _state
from ui_pkg.theme import BRAND_MARK_SVG, NOTEMINDS_HEAD_HTML
from ui_pkg.widgets import status_chip

from ui_pkg.tabs.add_note import build_add_note_tab
from ui_pkg.tabs.archive import build_archive_tab
from ui_pkg.tabs.chat import build_chat_tab
from ui_pkg.tabs.graph_tab import build_graph_tab
from ui_pkg.tabs.import_ import build_import_tab
from ui_pkg.tabs.onboarding import maybe_show_onboarding
from ui_pkg.tabs.photo import build_photo_tab
from ui_pkg.tabs.privacy import build_privacy_tab
from ui_pkg.tabs.schedule import build_schedule_tab
from ui_pkg.tabs.search import build_search_tab
from ui_pkg.tabs.settings import build_settings_tab
from ui_pkg.tabs.study import build_study_tab
from ui_pkg.tabs.tasks import build_tasks_tab


# Tabs reference `_agent`, `_vector_store`, `_deck`, `_GRAPH_REBUILD_HOOK` as
# bare names. They don't exist as app-module globals — Python falls through
# to this __getattr__, which reads the current value from ui_pkg.state. That
# way tab modules see the values set by init_backend() at startup, even
# though they were imported before init ran.
init_backend = _state.init_backend


def __getattr__(name):
    if name in ("_agent", "_vector_store", "_deck", "_GRAPH_REBUILD_HOOK"):
        return getattr(_state, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

@ui.page("/")
def main_page():
    # Force light mode and inject our theme on every page load
    ui.dark_mode().disable()
    # Use the OS's system font stack — no external font fetch, preserving the
    # "zero bytes to internet" guarantee. Modern OS fonts (SF Pro on macOS,
    # Segoe UI on Windows, Roboto on Android) are visually close to Inter.
    ui.add_head_html(NOTEMINDS_HEAD_HTML)

    # If backend init hasn't finished, render the splash and stop. The splash
    # polls _init_state and reloads this page when done becomes True, at which
    # point the rest of main_page (tabs, header, etc.) builds against a fully
    # initialised _state. Without this gate we'd build tabs referencing
    # _agent / _vector_store before they exist.
    if not _state.get_init_state()["done"]:
        from ui_pkg.splash import render_splash
        render_splash()
        return

    # Header bar — brand mark + wordmark + tagline + live status pills
    with ui.header().classes("nm-header").style(
        "padding: 12px 24px; min-height: 56px;"
    ):
        with ui.row().classes("nm-header__brand items-center gap-3").style("margin: 0;"):
            ui.html(
                '<div class="nm-header__logo">'
                + BRAND_MARK_SVG.replace(
                    'viewBox="0 0 64 64"',
                    'viewBox="0 0 64 64" width="20" height="20"',
                ).replace(
                    '<rect width="64" height="64" rx="14" fill="#C96442"/>', ''
                )
                + '</div>'
            )
            ui.label("NoteMinds").classes("nm-header__title")
            ui.label("·").classes("nm-header__divider")
            ui.label("Local AI for your notes").classes("nm-header__sub")
        ui.space()
        status_chip()

    # Shell: 220 px sidebar + main content. Sidebar drives a hidden ui.tabs.
    with ui.element("div").classes("nm-shell"):
        # ── Sidebar ──
        sidebar_items: dict = {}

        def _activate(name: str):
            tabs.set_value(name)
            for n, btn in sidebar_items.items():
                if n == name:
                    btn.classes(add="is-active")
                else:
                    btn.classes(remove="is-active")

        # Expose so the onboarding CTAs and Settings → About can switch tabs.
        _state._activate_tab = _activate

        def _sidebar_item(label: str, icon: str, tab_name: str,
                          count: Optional[int] = None):
            """Use ui.button but force the inactive color via Quasar props,
            otherwise NiceGUI's default color='primary' tints every icon coral.
            Counts are appended after the label via a tiny ui.html slot."""
            btn = (
                ui.button(on_click=lambda n=tab_name: _activate(n))
                .props('flat align=left no-caps text-color=stone-7')
                .classes("nm-sidebar__item")
            )
            with btn:
                ui.html(
                    f'<span class="material-icons">{icon}</span>'
                    f'<span style="flex:1;text-align:left;">{label}</span>'
                    + (f'<span class="nm-sidebar__count">{count}</span>'
                       if count is not None and count > 0 else '')
                )
            sidebar_items[tab_name] = btn
            return btn

        # Live counts for sidebar badges (best-effort; failures = no badge)
        def _count_open_tasks():
            try:
                p = Path(config.TASKS_FILE)
                if p.exists():
                    return sum(1 for t in json.loads(p.read_text(encoding="utf-8"))
                               if (t.get("status") or ("done" if t.get("done") else "pending")) == "pending")
            except Exception:
                pass
            return None

        def _count_upcoming_events():
            try:
                from datetime import datetime
                p = Path(config.SCHEDULE_FILE)
                if p.exists():
                    today = datetime.now().date().isoformat()
                    return sum(
                        1 for e in json.loads(p.read_text(encoding="utf-8"))
                        if not e.get("done") and (e.get("date") or "") >= today
                    )
            except Exception:
                pass
            return None

        def _count_due_cards():
            try:
                d = _state._deck
                return d.count_due() if d and hasattr(d, "count_due") else None
            except Exception:
                return None

        with ui.element("nav").classes("nm-sidebar"):
            ui.html('<div class="nm-sidebar__group">Workspace</div>')
            _sidebar_item("Mnemo", "chat", "Mnemo")
            _sidebar_item("Add Note", "note_add", "Add Note")
            _sidebar_item("Search", "search", "Search")
            _sidebar_item("Graph", "hub", "Graph")
            _sidebar_item("Archive", "inventory_2", "Archive")

            ui.html('<div class="nm-sidebar__group">Plan</div>')
            _sidebar_item("Tasks", "task_alt", "Tasks", _count_open_tasks())
            _sidebar_item("Schedule", "calendar_month", "Schedule",
                          _count_upcoming_events())
            _sidebar_item("Study", "school", "Study", _count_due_cards())

            ui.html('<div class="nm-sidebar__group">Capture &amp; system</div>')
            _sidebar_item("Photo", "photo_camera", "Photo")
            _sidebar_item("Import", "upload_file", "Import")
            _sidebar_item("Privacy", "lock", "Privacy")
            _sidebar_item("Settings", "settings", "Settings")

            # Footer — small icon + text per prototype, NOT a coral pill
            ui.html(
                '<div class="nm-sidebar__footer">'
                '<span class="material-icons" style="font-size:14px;color:var(--nm-success);">verified_user</span>'
                'Offline since boot'
                '</div>'
            )

        # ── Main content ──
        with ui.element("main").classes("nm-main"):
            with ui.element("div").classes("nm-content"):
                with ui.tabs().classes("nm-tabs-hidden") as tabs:
                    t_chat = ui.tab("Mnemo", icon="chat")
                    t_add = ui.tab("Add Note", icon="note_add")
                    t_search = ui.tab("Search", icon="search")
                    t_graph = ui.tab("Graph", icon="hub")
                    t_archive = ui.tab("Archive", icon="inventory_2")
                    t_tasks = ui.tab("Tasks", icon="task_alt")
                    t_schedule = ui.tab("Schedule", icon="calendar_month")
                    t_study = ui.tab("Study", icon="school")
                    t_photo = ui.tab("Photo", icon="photo_camera")
                    t_import = ui.tab("Import", icon="upload_file")
                    t_privacy = ui.tab("Privacy", icon="lock")
                    t_settings = ui.tab("Settings", icon="settings")

                with ui.tab_panels(tabs, value=t_chat).classes(
                    "w-full bg-transparent"
                ).style("background: transparent !important; box-shadow: none;"):
                    with ui.tab_panel(t_chat):
                        build_chat_tab()
                    with ui.tab_panel(t_add):
                        build_add_note_tab()
                    with ui.tab_panel(t_search):
                        build_search_tab()
                    with ui.tab_panel(t_graph):
                        build_graph_tab()
                    with ui.tab_panel(t_archive):
                        build_archive_tab()
                    with ui.tab_panel(t_tasks):
                        build_tasks_tab()
                    with ui.tab_panel(t_schedule):
                        build_schedule_tab()
                    with ui.tab_panel(t_study):
                        build_study_tab()
                    with ui.tab_panel(t_photo):
                        build_photo_tab()
                    with ui.tab_panel(t_import):
                        build_import_tab()
                    with ui.tab_panel(t_privacy):
                        build_privacy_tab()
                    with ui.tab_panel(t_settings):
                        build_settings_tab()

        # Mark the initial tab active in the sidebar
        sidebar_items["Mnemo"].classes(add="is-active")

    # Quick capture: floating "+" button + Ctrl+Shift+N hotkey, available
    # from every tab. Drops a raw note straight into the pipeline.
    _build_quick_capture()

    # Show onboarding dialog on first visit (after layout is built)
    maybe_show_onboarding()


def _build_quick_capture():
    """Global quick-capture dialog with a Ctrl/Cmd+Shift+N hotkey and a
    floating action button. Sends the textarea content through the same
    note_pipeline.process_note that the Add Note tab uses, so a note dropped
    here picks up category/priority/tags/people/dates and updates the graph."""
    capture_state = {"busy": False}

    with ui.dialog() as dialog, ui.card().classes("nm-card").style(
        "padding: 18px; width: min(560px, 92vw); gap: 12px;"
    ):
        ui.html(
            '<div style="display:flex;align-items:center;gap:8px;'
            'font-size:14px;font-weight:600;color:var(--nm-text);">'
            '<span class="material-icons" style="font-size:18px;'
            'color:var(--nm-accent);">bolt</span>'
            'Quick capture'
            '<span style="margin-left:auto;font-size:11px;font-weight:400;'
            'color:var(--nm-text-3);">'
            '<kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>N</kbd></span>'
            '</div>'
            '<div style="font-size:12px;color:var(--nm-text-3);'
            'margin-top:-4px;">'
            'Drop any thought. Mnemo categorizes, extracts dates and people, '
            'and saves it locally.'
            '</div>'
        )
        textarea = (
            ui.textarea(placeholder="e.g.  Idea: rewrite the import pipeline as a stream …")
            .props("borderless autogrow autofocus")
            .classes("w-full")
            .style("border: 1px solid var(--nm-border); border-radius: 10px;"
                   "padding: 10px; min-height: 120px; background: var(--nm-bg-2);")
        )
        with ui.row().classes("w-full no-wrap items-center").style(
            "justify-content: flex-end; gap: 8px; margin-top: 4px;"
        ):
            busy = ui.html(
                '<span style="font-size:12px;color:var(--nm-text-3);'
                'display:inline-flex;align-items:center;gap:6px;margin-right:6px;">'
                '<span class="nm-pulse-dot"></span> Saving…</span>'
            )
            busy.style("display: none;")
            cancel_btn = ui.button("Cancel").props("flat color=stone-7")
            save_btn = ui.button("Save note", icon="auto_fix_high") \
                .props("color=orange-9")

    async def _save():
        raw = (textarea.value or "").strip()
        if not raw or capture_state["busy"]:
            return
        capture_state["busy"] = True
        save_btn.props("loading disable")
        busy.style("display: inline-flex;")
        try:
            await asyncio.to_thread(
                note_pipeline.process_note,
                raw, "quick_capture", _state.model_generate,
                _state._vector_store, None, "quick capture", "",
            )
            try:
                privacy_monitor.increment("local_inference_calls")
                privacy_monitor.increment("notes_processed")
            except Exception:
                pass
            textarea.value = ""
            ui.notify("Note captured", position="bottom")
            dialog.close()
            hook = (_state._GRAPH_RERENDER_HOOK or _state._GRAPH_REBUILD_HOOK)
            if hook:
                try:
                    hook()
                except Exception:
                    pass
        except Exception as e:
            ui.notify(f"Capture failed: {e}", type="negative", position="bottom")
        finally:
            capture_state["busy"] = False
            save_btn.props(remove="loading disable")
            busy.style("display: none;")

    save_btn.on("click", _save)
    cancel_btn.on("click", dialog.close)
    textarea.on("keydown.ctrl.enter.prevent", _save)
    textarea.on("keydown.meta.enter.prevent", _save)
    # Esc closes — bound on the textarea (which holds focus when dialog opens).
    textarea.on("keydown.escape", dialog.close)

    # Floating action button — bottom-right, hovers above all tabs.
    ui.html(
        '<button id="nm-quick-fab" title="Quick capture (Ctrl+Shift+N)" '
        'style="position:fixed;right:24px;bottom:24px;width:52px;height:52px;'
        'border-radius:50%;border:none;background:var(--nm-accent);'
        'color:#fff;cursor:pointer;box-shadow:0 6px 18px rgba(201,100,66,0.35);'
        'display:flex;align-items:center;justify-content:center;z-index:1000;'
        'transition:transform 0.12s ease, box-shadow 0.12s ease;" '
        'onmouseover="this.style.transform=\'scale(1.06)\';" '
        'onmouseout="this.style.transform=\'scale(1)\';">'
        '<span class="material-icons" style="font-size:24px;">add</span>'
        '</button>'
    )

    # Global hotkey: Ctrl/Cmd + Shift + N anywhere on the page opens the
    # dialog. Skips when the user is already typing into the dialog's own
    # textarea (it has autofocus) so the shortcut can also be used to close
    # it via Esc. Also wires the FAB click to the same open path.
    def _open_quick_capture(_e=None):
        if _state.is_demo():
            if _state._activate_tab:
                _state._activate_tab("Settings")
            ui.notify(
                "Activate a license to capture your own notes",
                type="warning", position="bottom",
            )
            return
        dialog.open()

    ui.on("nm_quick_capture_open", _open_quick_capture)
    ui.add_body_html(
        '<script>'
        '(function(){'
        '  function fire(){'
        '    if (window.emitEvent) { window.emitEvent("nm_quick_capture_open", {}); }'
        '  }'
        '  document.addEventListener("keydown", function(e){'
        '    const k = (e.key||"").toLowerCase();'
        '    if((e.ctrlKey||e.metaKey) && e.shiftKey && k==="n"){'
        '      e.preventDefault(); fire();'
        '    }'
        '  }, true);'
        '  document.addEventListener("click", function(e){'
        '    const fab = e.target.closest && e.target.closest("#nm-quick-fab");'
        '    if(fab){ fire(); }'
        '  }, true);'
        '})();'
        '</script>'
    )


# ── Background license revalidation ──────────────────────────────────────────
#
# Token TTL is 30 days; license_client.should_revalidate() is True once the
# local token is within ~5 days of expiry. We tick every 6 hours so a user who
# leaves the app open across that window picks up a fresh token silently. A
# dead license server or no connection is non-fatal — the worker just retries
# next tick, and the UI keeps working until the token actually expires.

_REVALIDATE_TICK_SECONDS = 6 * 3600


async def _revalidate_worker():
    # First tick: small delay so the worker doesn't race with init_backend.
    await asyncio.sleep(60)
    while True:
        try:
            if license_client.should_revalidate():
                result = await asyncio.to_thread(license_client.revalidate)
                if result.state == "active":
                    print(f"[license] silent revalidate OK "
                          f"(expires_at={result.expires_at})")
                    _state.notify_license_changed()
                else:
                    print(f"[license] revalidate returned {result.state}: "
                          f"{result.detail}")
        except Exception as e:
            print(f"[license] revalidate worker error: {e}")
        await asyncio.sleep(_REVALIDATE_TICK_SECONDS)


ng_app.on_startup(lambda: asyncio.create_task(_revalidate_worker()))


# Run init_backend in a background thread once the server is up so the splash
# page can render immediately. The previous design called init_backend() before
# ui.run(), which meant Phi load (~10-30s on GPU, longer on CPU) blocked the
# entire startup with no visual feedback — the user just stared at a console.
ng_app.on_startup(
    lambda: asyncio.create_task(asyncio.to_thread(init_backend))
)


# ── Entry point ──────────────────────────────────────────────────────────────

if __name__ in {"__main__", "__mp_main__"}:
    # NoteMinds runs as an HTTP server here; the native desktop window
    # is opened by launcher.py, which spawns this script as a subprocess
    # and points pywebview at http://127.0.0.1:7860. The launcher pattern
    # avoids NiceGUI native=True, whose multiprocessing.spawn child
    # re-imports our transformers stack and crashes on Windows.
    ui.run(
        # Listen on loopback only — exposing 0.0.0.0 would let anyone on
        # the LAN reach the user's notes. Override with NOTEMINDS_HOST
        # if you need network access during dev.
        host=os.environ.get("NOTEMINDS_HOST", "127.0.0.1"),
        # Launcher picks a free port from 7860-7870 and passes it via
        # env var, so two NoteMinds installs (or a collision with
        # Gradio / SD WebUI) don't break startup.
        port=int(os.environ.get("NOTEMINDS_PORT", "7860")),
        title="NoteMinds — Local AI Notes",
        favicon="static/mnemo-favicon.svg",
        dark=False,          # force light mode (we have a warm cream theme)
        reload=False,
        show=False,          # don't auto-open browser (launcher provides the window)
        show_welcome_message=False,  # don't print the "NiceGUI ready to go" message
        storage_secret="noteminds-local-secret",
    )
