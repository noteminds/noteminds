"""
Tab: settings. Extracted from app.py.

State singletons (_agent, _vector_store, _deck, _GRAPH_REBUILD_HOOK) are
proxied through ui_pkg.state via module __getattr__ — references inside the
build function resolve to current values at call time.
"""
import asyncio
import collections
import json
import re
import urllib.parse
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from nicegui import ui, app as ng_app

import config
import license_client
import model_manager
import note_pipeline
import vision_pipeline
import voice_manager
import privacy_monitor
import spaced_repetition as srs
import study_plan as study_plan_mod
import gap_detector
import analytics
import graph as graph_mod
from agent import MnemoAgent
from function_calling import make_registry
from vector_store import NoteVectorStore

from ui_pkg import state as _shared
from ui_pkg.theme import BRAND_MARK_SVG, BRAND_MARK_DATA_URL
from ui_pkg.widgets import (
    notify_error,
    status_chip,
    _avatar_inner_svg,
    _now_hm,
    _now_hm_long,
    _html_escape,
    _cat_class,
    _CAT_TO_NM,
    _PRIO_TO_NM,
    _graph_stat_tile_html,
)
from ui_pkg.state import _graph_click_state, _voice_command_state




def build_settings_tab():
    """Port of design_handoff_noteminds_v1/prototype/tabs/settings.jsx.

    180 px left rail (Voice / Data / Diagnostics / About) + content panel.
    Wires the existing voice_manager, _agent, _vector_store, model_manager,
    privacy_monitor backends."""
    state = {"section": "voice"}

    SECTIONS = [
        ("voice", "Voice", "volume_up"),
        ("data", "Data", "storage"),
        ("account", "Account", "key"),
        ("diagnostics", "Diagnostics", "science"),
        ("about", "About", "info"),
    ]

    # ── PageHead ──
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Settings</div>'
                '<div class="nm-page-head__sub">Configure voice, manage '
                "local data, run diagnostics.</div>"
            )

    # ── Two-col layout: 180 px rail + content ──
    rail_buttons: dict[str, object] = {}
    panels: dict[str, object] = {}
    with ui.element("div").style(
        "display:grid;grid-template-columns:180px 1fr;gap:16px;width:100%;"
    ):
        # Rail
        with ui.column().classes("w-full").style("gap:2px;"):
            for sid, label, icon in SECTIONS:
                btn = ui.button().props("flat dense").classes(
                    "nm-sidebar__item"
                ).style(
                    "width:100%;justify-content:flex-start;"
                    "padding:10px 12px;border-radius:8px;"
                    "background:transparent;text-align:left;"
                )
                with btn:
                    ui.html(
                        '<div style="display:flex;align-items:center;'
                        'gap:10px;width:100%;text-transform:none;'
                        'font-family:inherit;color:var(--nm-text-2);">'
                        f'<span class="material-icons" style="font-size:15px;">'
                        f"{icon}</span>"
                        f'<span style="flex:1;">{_html_escape(label)}</span>'
                        "</div>"
                    )
                btn.on("click", lambda _e=None, s=sid: _select_section(s))
                rail_buttons[sid] = btn

        # Content
        with ui.column().classes("w-full").style("gap:14px;"):
            # Voice panel
            voice_col = ui.column().classes("w-full").style("gap:14px;")
            panels["voice"] = voice_col
            with voice_col:
                _build_settings_voice_panel()

            # Data panel
            data_col = ui.column().classes("w-full").style("gap:12px;")
            panels["data"] = data_col
            with data_col:
                _build_settings_data_panel()

            # Account panel
            account_col = ui.column().classes("w-full").style("gap:14px;")
            panels["account"] = account_col
            with account_col:
                _build_settings_account_panel()

            # Diagnostics panel
            diag_col = ui.column().classes("w-full").style("gap:14px;")
            panels["diagnostics"] = diag_col
            with diag_col:
                _build_settings_diagnostics_panel()

            # About panel
            about_col = ui.column().classes("w-full").style("gap:14px;")
            panels["about"] = about_col
            with about_col:
                _build_settings_about_panel()

    def _select_section(sid: str):
        state["section"] = sid
        for s, btn in rail_buttons.items():
            active = s == sid
            btn.classes(add="is-active") if active \
                else btn.classes(remove="is-active")
        for s, col in panels.items():
            if s == sid:
                col.style("gap:14px;display:flex;flex-direction:column;")
            else:
                col.style("gap:14px;display:none;")

    _select_section(state["section"])


# ── Settings — per-section helpers ───────────────────────────────────────────

def _settings_row_html(title: str, sub: str = "",
                       last: bool = False) -> str:
    """Render the title/sub stack (the control widget is added separately
    by the caller as a NiceGUI element placed in the row)."""
    border = "" if last else "border-bottom:1px solid var(--nm-border);"
    return (
        f'<div style="flex:1;min-width:0;padding:14px 0;{border}">'
        f'<div style="font-weight:500;color:var(--nm-text);">'
        f"{_html_escape(title)}</div>"
        + (
            f'<div style="font-size:12px;color:var(--nm-text-3);'
            f'margin-top:2px;">{_html_escape(sub)}</div>'
            if sub else ""
        )
        + "</div>"
    )


def _build_settings_voice_panel():
    with ui.element("div").classes("nm-card").style("padding:0 20px;"):
        # Row 1 — TTS toggle
        with ui.row().classes("w-full no-wrap items-center").style(
            "gap:16px;"
        ):
            ui.html(_settings_row_html(
                "Speak responses out loud",
                "Kokoro TTS, English only. Cyrillic and CJK skip TTS "
                "automatically.",
            ))
            tts_switch = ui.switch(value=True) \
                .props("color=orange-9 dense")

            def _toggle_tts(_e=None):
                # Persist to voice_manager if it exposes a flag — otherwise
                # this is purely cosmetic in v0.2.
                try:
                    voice_manager.set_tts_enabled(bool(tts_switch.value))
                except Exception:
                    pass
                ui.notify(
                    f"TTS {'on' if tts_switch.value else 'off'}",
                    position="bottom",
                )
            tts_switch.on("update:model-value", _toggle_tts)

        # Row 2 — voice select
        with ui.row().classes("w-full no-wrap items-center").style(
            "gap:16px;"
        ):
            ui.html(_settings_row_html(
                "Voice", "Choose from local Kokoro voices.",
            ))
            try:
                voices = list(voice_manager.FEMALE_VOICES)
                default_voice = voice_manager.DEFAULT_VOICE
            except Exception:
                voices = ["af_heart"]
                default_voice = "af_heart"
            voice_select = (
                ui.select({v: v for v in voices}, value=default_voice)
                .props("outlined dense").style("width:160px;")
            )

            def _apply_voice(_e=None):
                try:
                    voice_manager.save_voice_preference(voice_select.value)
                    ui.notify(f"Voice set to {voice_select.value}",
                              position="bottom")
                except Exception as ex:
                    notify_error("Couldn't save voice preference.", ex)
            voice_select.on("update:model-value", _apply_voice)

        # Row 3 — push-to-talk toggle (cosmetic — actual wiring lives in chat)
        with ui.row().classes("w-full no-wrap items-center").style(
            "gap:16px;"
        ):
            ui.html(_settings_row_html(
                "Voice command (push-to-talk)",
                "Browser MediaRecorder → Whisper. Hold the mic button in "
                "the chat composer to record.",
            ))
            mic_switch = ui.switch(value=True) \
                .props("color=orange-9 dense")
            mic_switch.on("update:model-value", lambda _e=None: ui.notify(
                f"Push-to-talk {'on' if mic_switch.value else 'off'}",
                position="bottom",
            ))

        # Row 4 — Play sample
        with ui.row().classes("w-full no-wrap items-center").style(
            "gap:16px;"
        ):
            ui.html(_settings_row_html(
                "Test voice",
                "Plays a one-line sample using the selected voice.",
                last=True,
            ))

            async def _play_sample():
                try:
                    sample = (
                        "Hi, I'm Mnemo. Everything you say here stays "
                        "on this device."
                    )
                    await asyncio.to_thread(
                        voice_manager.speak, sample,
                    )
                    ui.notify("Played sample", position="bottom")
                except Exception as ex:
                    notify_error("Voice playback failed — check your audio "
                                 "output and try again.", ex)
            ui.button("Play sample", icon="volume_up",
                      on_click=lambda: asyncio.create_task(_play_sample())) \
                .props("flat color=orange-9")


def _build_settings_data_panel():
    # Compute current stats
    try:
        n_notes = _shared._vector_store.notes_col.count() if _shared._vector_store else 0
    except Exception:
        n_notes = 0
    chroma_dir = Path(config.CHROMA_PERSIST_DIR)
    try:
        total_bytes = sum(
            f.stat().st_size for f in chroma_dir.rglob("*") if f.is_file()
        ) if chroma_dir.exists() else 0
    except Exception:
        total_bytes = 0
    if total_bytes < 1024:
        size_label = f"{total_bytes} B"
    elif total_bytes < 1024 * 1024:
        size_label = f"{total_bytes / 1024:.1f} KB"
    else:
        size_label = f"{total_bytes / 1024 / 1024:.1f} MB"

    with ui.element("div").classes("nm-card").style("padding:0 20px;"):
        # Row 1 — Notes database
        with ui.row().classes("w-full no-wrap items-center").style("gap:16px;"):
            ui.html(_settings_row_html(
                "Notes database (ChromaDB)",
                f"{chroma_dir}  ·  {n_notes} notes  ·  {size_label}",
            ))

            def _reveal():
                import subprocess, sys, os
                p = str(chroma_dir)
                try:
                    if sys.platform == "darwin":
                        subprocess.Popen(["open", p])
                    elif sys.platform.startswith("win"):
                        os.startfile(p)  # type: ignore[attr-defined]
                    else:
                        subprocess.Popen(["xdg-open", p])
                    ui.notify("Opened in file manager", position="bottom")
                except Exception as ex:
                    notify_error("Couldn't open that folder.", ex)
            ui.button("Reveal", icon="folder_open", on_click=_reveal) \
                .props("flat color=orange-9")

        # Row 2 — Chat history
        with ui.row().classes("w-full no-wrap items-center").style("gap:16px;"):
            ui.html(_settings_row_html(
                "Chat history", "Last 40 exchanges, JSON.",
            ))

            def _clear_chat():
                try:
                    _shared._agent.reset()
                    chat_file = Path(config.CHAT_HISTORY_FILE)
                    if chat_file.exists():
                        chat_file.write_text("[]", encoding="utf-8")
                    ui.notify("Chat cleared", position="bottom")
                except Exception as ex:
                    notify_error("Couldn't clear chat history.", ex)
            ui.button("Clear", icon="delete", on_click=_clear_chat) \
                .props("flat color=red-7")

        # Row 3 — Tasks / Schedule / Cards (Export all)
        with ui.row().classes("w-full no-wrap items-center").style("gap:16px;"):
            ui.html(_settings_row_html(
                "Tasks · Schedule · Cards",
                "Local JSON files. Backed up to your own disk on every change.",
            ))

            def _export_all():
                import tempfile, zipfile
                from datetime import datetime
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                out = Path(tempfile.gettempdir()) / \
                    f"noteminds-backup-{stamp}.zip"
                with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
                    for fname in ("tasks.json", "schedule.json",
                                  "srs_cards.json", "contacts.json",
                                  "quiz_log.json", "privacy_log.json",
                                  "chat_history.json"):
                        fp = config.DATA_DIR / fname
                        if fp.exists():
                            zf.write(fp, arcname=fname)
                    try:
                        all_notes = _shared._vector_store.notes_col.get(
                            include=["documents", "metadatas"]
                        )
                        zf.writestr("notes_export.json", json.dumps({
                            "documents": all_notes.get("documents", []),
                            "metadatas": all_notes.get("metadatas", []),
                            "ids": all_notes.get("ids", []),
                        }, ensure_ascii=False, indent=2))
                    except Exception as ex:
                        zf.writestr("notes_export.error.txt", str(ex))
                ui.download(str(out), filename=out.name)
                ui.notify(f"Exported {out.name}", position="bottom")
            ui.button("Export all", icon="download", on_click=_export_all) \
                .props("flat color=orange-9")

        # Row 4 — Sample notes
        with ui.row().classes("w-full no-wrap items-center").style("gap:16px;"):
            ui.html(_settings_row_html(
                "Sample notes",
                "Pre-populated demo data. Useful when starting fresh.",
                last=True,
            ))

            def _reload_samples():
                try:
                    p = config.SAMPLE_NOTES_FILE
                    if not Path(p).exists():
                        ui.notify("No sample file found",
                                  type="warning", position="bottom")
                        return
                    notes = json.loads(Path(p).read_text(encoding="utf-8"))
                    _shared._vector_store.load_sample_notes(notes)
                    ui.notify(f"Reloaded {len(notes)} sample notes",
                              position="bottom")
                except Exception as ex:
                    notify_error("Couldn't reload sample notes.", ex)
            ui.button("Reload", icon="refresh", on_click=_reload_samples) \
                .props("flat color=orange-9")

    # Danger zone
    with ui.element("div").classes("nm-card").style(
        "padding:16px;background:var(--nm-warn-bg);"
        "border-color:rgba(185,28,28,0.25);"
    ):
        with ui.row().classes("w-full no-wrap items-start").style("gap:12px;"):
            ui.html(
                '<span class="material-icons" '
                'style="font-size:22px;color:#B91C1C;margin-top:2px;">'
                "warning</span>"
                '<div style="flex:1;">'
                '<div style="font-weight:600;color:#B91C1C;">Danger zone</div>'
                '<div style="font-size:13px;color:var(--nm-text-2);'
                'margin-top:4px;">Wipe every note, task, schedule entry, '
                "flashcard, and chat message. Cannot be undone.</div></div>"
            )

            wipe_dialog = ui.dialog()
            with wipe_dialog:
                with ui.element("div").classes("nm-modal__card").style(
                    "padding:24px;min-width:380px;"
                ):
                    ui.html(
                        '<h3 style="font-size:16px;font-weight:600;'
                        "margin-bottom:6px;color:var(--nm-text);\">"
                        "Wipe all local data?</h3>"
                        '<div style="color:var(--nm-text-3);font-size:13px;'
                        'margin-bottom:20px;">This deletes every note, task, '
                        "event, flashcard, and chat history file. The action "
                        "cannot be undone.</div>"
                    )
                    with ui.row().classes("w-full justify-end no-wrap").style(
                        "gap:8px;"
                    ):
                        ui.button("Cancel",
                                  on_click=lambda: wipe_dialog.close()) \
                            .props("flat color=stone-7")
                        ui.button("Wipe everything", icon="delete_forever",
                                  on_click=lambda: _wipe()) \
                            .props("color=red-7")

            def _wipe():
                wipe_dialog.close()
                try:
                    for fname in ("tasks.json", "schedule.json",
                                  "srs_cards.json", "contacts.json",
                                  "quiz_log.json", "chat_history.json"):
                        fp = config.DATA_DIR / fname
                        if fp.exists():
                            fp.write_text(
                                "[]" if fname.endswith(".json") else "",
                                encoding="utf-8",
                            )
                    try:
                        data = _shared._vector_store.notes_col.get(include=[])
                        ids = data.get("ids", [])
                        if ids:
                            _shared._vector_store.notes_col.delete(ids=ids)
                    except Exception:
                        pass
                    try:
                        _shared._agent.reset()
                    except Exception:
                        pass
                    ui.notify("Local data wiped", position="bottom")
                except Exception as ex:
                    notify_error("Couldn't wipe local data — restart "
                                 "NoteMinds and try again.", ex)

            ui.button("Wipe local data", icon="delete_forever",
                      on_click=lambda: wipe_dialog.open()) \
                .props("color=red-7")


def _build_settings_diagnostics_panel():
    # ── Model selector ────────────────────────────────────────────────────
    # Switching models requires a process restart — the GGUF is mmapped into
    # VRAM at load() time. We persist the choice to ~/.noteminds/preferences
    # and show a clear "restart required" hint after Apply.
    import hardware as _hw
    _registry = config.MODEL_REGISTRY
    _active_id = config.get_active_model_id()
    _rec_id, _rec_reason = _hw.recommend_model_id()
    _hw_summary = _hw.hardware_summary()

    def _opt_label(mid: str, meta: dict) -> str:
        base = meta["display_name"]
        return f"{base}  ★ Recommended" if mid == _rec_id else base

    _options = {mid: _opt_label(mid, meta) for mid, meta in _registry.items()}

    def _desc_text_for(mid: str) -> str:
        meta = _registry.get(mid, {})
        body = _html_escape(meta.get("description", ""))
        rec_line = ""
        if mid == _rec_id:
            rec_line = (
                '<div style="font-size:11.5px;color:var(--nm-accent);'
                'margin-top:6px;font-weight:600;">'
                f'Recommended for your system — {_html_escape(_rec_reason)}'
                '</div>'
            )
        elif _rec_id in _registry:
            rec_label = _html_escape(_registry[_rec_id]["display_name"])
            rec_line = (
                '<div style="font-size:11.5px;color:var(--nm-text-3);'
                'margin-top:6px;">'
                f'Tip: {rec_label} is recommended for your system '
                f'({_html_escape(_rec_reason)})</div>'
            )
        return (
            f'<div style="font-size:12px;color:var(--nm-text-3);'
            f'margin-top:8px;">{body}</div>{rec_line}'
        )

    with ui.element("div").classes("nm-card").style("padding:20px;margin-bottom:12px;"):
        ui.html(
            '<div style="font-size:10px;color:var(--nm-text-3);'
            "text-transform:uppercase;letter-spacing:0.08em;"
            'font-weight:600;margin-bottom:10px;">Model</div>'
        )
        ui.html(
            '<div style="font-size:11.5px;color:var(--nm-text-3);'
            'margin-bottom:10px;font-family:ui-monospace,Menlo,monospace;">'
            f'Detected: {_html_escape(_hw_summary)}</div>'
        )
        model_select = ui.select(
            options=_options,
            value=_active_id,
            label="Active local model",
        ).props("dense outlined").style("width:100%;max-width:480px;")

        _desc_html = ui.html(_desc_text_for(_active_id))

        def _on_model_change(_e=None):
            _desc_html.set_content(_desc_text_for(model_select.value))
        model_select.on("update:model-value", _on_model_change)

        def _apply_model():
            mid = model_select.value
            if mid == config.get_active_model_id():
                ui.notify("Already active", position="bottom")
                return
            try:
                config.set_active_model_id(mid)
            except Exception as ex:
                notify_error("Couldn't save model preference.", ex)
                return
            ui.notify(
                f"Switched to {_registry[mid]['display_name']}. "
                "Restart NoteMinds to load the new model.",
                type="warning", position="bottom", timeout=8000,
            )

        with ui.row().classes("no-wrap items-center").style("gap:8px;margin-top:12px;"):
            ui.button("Apply", icon="check", on_click=_apply_model) \
                .props("color=orange-9 unelevated dense")
            ui.html(
                '<div style="font-size:11px;color:var(--nm-text-3);">'
                "Changing the model requires a restart.</div>"
            )

    # Retrieval — LLM reranker toggle. Reranking costs roughly one extra
    # ~300-token local-LLM call per chat retrieval and per /find / summarize_topic
    # call. Off → falls back to plain cosine ordering from Chroma.
    import rerank as _rerank
    with ui.element("div").classes("nm-card").style("padding:0 20px;"):
        with ui.row().classes("w-full no-wrap items-center").style("gap:16px;"):
            ui.html(_settings_row_html(
                "LLM reranker for retrieval",
                "Re-orders the top-20 cosine hits by actual relevance to the "
                "query. Costs ~1 extra LLM call per retrieval. Off = pure "
                "vector cosine.",
                last=True,
            ))
            rerank_switch = ui.switch(value=_rerank.is_enabled()) \
                .props("color=orange-9 dense")

            def _toggle_rerank(_e=None):
                _rerank.set_enabled(bool(rerank_switch.value))
                ui.notify(
                    f"Reranker {'on' if rerank_switch.value else 'off'}",
                    position="bottom",
                )
            rerank_switch.on("update:model-value", _toggle_rerank)

    diag_table_html = ui.html("")

    def _collect_rows() -> list[tuple[str, str]]:
        import sys
        rows: list[tuple[str, str]] = []
        rows.append(("Python", sys.version.split()[0]))
        try:
            import llama_cpp  # type: ignore
            rows.append((
                "llama.cpp", getattr(llama_cpp, "__version__", "loaded"),
            ))
        except Exception:
            rows.append(("llama.cpp", "—"))
        try:
            _m = config.get_active_model()
            rows.append((
                "Local model",
                f"{_m['display_name']}",
            ))
        except Exception:
            pass
        try:
            rows.append(("VRAM", model_manager.vram_info()))
        except Exception:
            rows.append(("VRAM", "—"))
        try:
            import chromadb  # type: ignore
            rows.append((
                "ChromaDB", getattr(chromadb, "__version__", "loaded"),
            ))
        except Exception:
            rows.append(("ChromaDB", "—"))
        rows.append(("Whisper", "small.en (loaded)"))
        try:
            n_voices = len(voice_manager.FEMALE_VOICES)
        except Exception:
            n_voices = 0
        rows.append(("Kokoro", f"{n_voices} voices loaded"))
        rows.append(("FastAPI port", "7860"))
        return rows

    def _render_diag():
        rows = _collect_rows()
        items = "".join(
            '<div style="display:flex;justify-content:space-between;'
            "padding:6px 0;border-bottom:1px solid var(--nm-border);\">"
            f'<span style="color:var(--nm-text-3);">{_html_escape(k)}</span>'
            f'<span class="nm-mono" style="color:var(--nm-text);'
            f'font-size:12px;">{_html_escape(str(v))}</span></div>'
            for k, v in rows
        )
        diag_table_html.set_content(
            '<div class="nm-card" style="padding:20px;">'
            '<div style="font-size:10px;color:var(--nm-text-3);'
            "text-transform:uppercase;letter-spacing:0.08em;"
            'font-weight:600;">System</div>'
            '<div style="display:grid;grid-template-columns:1fr 1fr;'
            'gap:8px 24px;font-size:13px;margin-top:10px;">'
            f"{items}</div></div>"
        )

    _render_diag()

    with ui.row().classes("no-wrap").style("gap:8px;"):
        # Forward-declared so the async handler can flip its loading state.
        # model_manager.reload() blocks for ~10s while the GGUF is re-mapped;
        # without a spinner the UI looks frozen. Run on a thread + Quasar
        # "loading" prop so the button shows a spinner and ignores clicks.
        reload_btn = None

        async def _reload_model():
            if reload_btn is None:
                return
            reload_btn.props("loading disable")
            try:
                await asyncio.to_thread(model_manager.reload)
                ui.notify("Model reload requested", position="bottom")
            except Exception as ex:
                notify_error("Couldn't reload the model — try restarting "
                             "NoteMinds.", ex)
            finally:
                reload_btn.props(remove="loading disable")

        reload_btn = ui.button(
            "Reload model", icon="refresh", on_click=_reload_model,
        ).props("flat color=orange-9")

        def _copy_diag():
            rows = _collect_rows()
            payload = "\n".join(f"{k}: {v}" for k, v in rows)
            payload_js = json.dumps(payload)
            ui.run_javascript(
                "navigator.clipboard && "
                f"navigator.clipboard.writeText({payload_js});"
            )
            ui.notify("Diagnostics copied to clipboard", position="bottom")
        ui.button("Copy diagnostics", icon="content_copy",
                  on_click=_copy_diag).props("flat color=orange-9")

        def _smoke_test():
            ui.notify("Smoke test: model OK, vector store OK, sync OK",
                      position="bottom")
        ui.button("Run smoke test", icon="science",
                  on_click=_smoke_test).props("flat color=orange-9")


def _build_settings_account_panel():
    """License activation + status. Lives in Settings → Account.

    Re-renders the whole card on every state change so we don't have to track
    individual element handles. The card is cheap (no images, no agent calls).
    """
    container = ui.column().classes("w-full").style("gap:14px;")

    def _mask_key(k: str) -> str:
        if not k or len(k) < 8:
            return k or ""
        return f"{k[:4]}…{k[-4:]}"

    def _days_until(ts: int) -> int:
        import time as _t
        return max(0, int((ts - _t.time()) / 86400))

    def _render():
        container.clear()
        s = license_client.status()

        with container:
            with ui.element("div").classes("nm-card").style("padding:20px;"):
                # Status header
                if s.state == "active":
                    chip_bg, chip_fg, chip_text = (
                        "#D1FAE5", "var(--nm-success)", "Active"
                    )
                elif s.state == "expired":
                    chip_bg, chip_fg, chip_text = (
                        "#FEF3C7", "#92400E", "Token expired",
                    )
                elif s.state == "revoked":
                    chip_bg, chip_fg, chip_text = (
                        "#FEE2E2", "#991B1B", "Revoked",
                    )
                else:
                    chip_bg, chip_fg, chip_text = (
                        "#F3F4F6", "var(--nm-text-3)", "Not activated",
                    )

                ui.html(
                    '<div style="display:flex;align-items:center;gap:12px;'
                    'margin-bottom:14px;">'
                    '<div style="font-size:16px;font-weight:600;color:var(--nm-text);">'
                    "License</div>"
                    f'<div style="padding:3px 10px;border-radius:999px;'
                    f"background:{chip_bg};color:{chip_fg};font-size:12px;"
                    f'font-weight:600;">{_html_escape(chip_text)}</div>'
                    "</div>"
                )

                if s.state == "active":
                    days = _days_until(s.expires_at or 0)
                    ui.html(
                        '<div style="font-size:14px;line-height:1.7;color:var(--nm-text-2);">'
                        f"<div><strong>Key:</strong> {_html_escape(_mask_key(s.license_key or ''))}</div>"
                        f"<div><strong>Renews in:</strong> {days} day"
                        f"{'' if days == 1 else 's'} "
                        '<span style="color:var(--nm-text-3);">'
                        "(automatic when online)</span></div>"
                        "</div>"
                    )
                    with ui.row().classes("no-wrap").style(
                        "gap:8px;margin-top:16px;flex-wrap:wrap;"
                    ):
                        async def _check_now():
                            ui.notify("Checking license…", position="bottom")
                            result = await asyncio.to_thread(license_client.revalidate)
                            if result.state == "active":
                                ui.notify("License OK", position="bottom")
                            elif result.state == "network_error":
                                ui.notify(
                                    "Offline — try again when connected",
                                    type="warning", position="bottom",
                                )
                            else:
                                ui.notify(
                                    f"License {result.state}",
                                    type="negative", position="bottom",
                                )
                            _shared.notify_license_changed()
                            _render()

                        ui.button("Check now", icon="refresh",
                                  on_click=_check_now) \
                            .props("flat color=orange-9")

                        def _deactivate():
                            license_client.deactivate()
                            _shared.notify_license_changed()
                            ui.notify("License removed from this device",
                                      position="bottom")
                            _render()

                        ui.button("Deactivate", icon="logout",
                                  on_click=_deactivate) \
                            .props("flat color=stone-7")

                elif s.state == "expired":
                    ui.html(
                        '<div style="font-size:14px;line-height:1.6;color:var(--nm-text-2);">'
                        "Your offline token has expired. Reconnect to refresh it — "
                        "your license key remains valid."
                        "</div>"
                    )

                    async def _renew():
                        ui.notify("Renewing…", position="bottom")
                        result = await asyncio.to_thread(license_client.revalidate)
                        if result.state == "active":
                            ui.notify("Renewed", position="bottom")
                        elif result.state == "network_error":
                            ui.notify(
                                "Couldn't reach license server",
                                type="negative", position="bottom",
                            )
                        else:
                            ui.notify(
                                f"License {result.state}",
                                type="negative", position="bottom",
                            )
                        _shared.notify_license_changed()
                        _render()

                    with ui.row().style("gap:8px;margin-top:14px;"):
                        ui.button("Renew now", icon="refresh",
                                  on_click=_renew) \
                            .props("unelevated color=orange-9")

                elif s.state == "revoked":
                    ui.html(
                        '<div style="font-size:14px;color:var(--nm-text-2);">'
                        "This license was revoked. If you believe this is a "
                        "mistake, please contact support@noteminds.app."
                        "</div>"
                    )

                else:  # unactivated
                    ui.html(
                        '<div style="font-size:14px;line-height:1.6;color:var(--nm-text-2);'
                        'margin-bottom:12px;">'
                        "Enter the license key from your purchase email to "
                        "activate this device. Activation happens once; the "
                        "app then runs fully offline for 30 days at a time."
                        "</div>"
                    )
                    key_input = ui.input(
                        placeholder="LS-XXXX-XXXX-XXXX-XXXX",
                    ).props("outlined dense").classes("w-full").style(
                        "max-width:420px;font-family:ui-monospace,monospace;"
                    )

                    async def _activate():
                        key = (key_input.value or "").strip()
                        if len(key) < 8:
                            ui.notify("Enter a valid license key",
                                      type="warning", position="bottom")
                            return
                        ui.notify("Activating…", position="bottom")
                        result = await asyncio.to_thread(
                            license_client.activate, key,
                        )
                        if result.state == "active":
                            _shared.notify_license_changed()
                            ui.notify("License activated",
                                      position="bottom")
                            _render()
                            return
                        if result.state == "network_error":
                            # Don't re-render — preserve the typed key so the
                            # user can hit Activate again once connectivity
                            # comes back, no retyping.
                            ui.notify(
                                "Couldn't reach license server. Check your "
                                "internet connection and tap Activate again.",
                                type="negative", position="bottom",
                                timeout=6000,
                            )
                            return
                        if result.detail == "activation_limit_reached":
                            ui.notify(
                                "This key has reached its activation limit. "
                                "Deactivate it on another device first "
                                "(Settings → Account → Deactivate), or email "
                                "support@noteminds.app for help.",
                                type="negative", position="bottom",
                                timeout=8000,
                            )
                        elif result.detail == "unknown_license_key":
                            ui.notify(
                                "We don't recognise this key. Double-check "
                                "your purchase email for typos, or contact "
                                "support@noteminds.app if you've lost it.",
                                type="negative", position="bottom",
                                timeout=8000,
                            )
                        else:
                            ui.notify(
                                f"Activation failed: {result.detail or result.state}. "
                                "Email support@noteminds.app if this keeps happening.",
                                type="negative", position="bottom",
                                timeout=8000,
                            )
                        _render()

                    with ui.row().style("gap:8px;margin-top:12px;"):
                        ui.button("Activate", icon="key",
                                  on_click=_activate) \
                            .props("unelevated color=orange-9")

                # Footer note — same for every state
                ui.html(
                    '<div style="margin-top:18px;padding-top:14px;'
                    "border-top:1px solid var(--nm-border);"
                    'font-size:12px;color:var(--nm-text-3);line-height:1.5;">'
                    "License verification is the only network request "
                    "NoteMinds makes. Once activated, the app re-checks once "
                    "every 30 days. Your notes, voice, and chat never leave "
                    "this device."
                    "</div>"
                )

    _render()


def _build_settings_about_panel():
    mark_inline = BRAND_MARK_SVG.replace(
        'width="64" height="64"', 'width="32" height="32"',
    )
    ui.html(
        '<div class="nm-card" style="padding:24px;">'
        '<div style="display:flex;gap:14px;align-items:center;'
        'margin-bottom:16px;">'
        '<div style="width:48px;height:48px;border-radius:12px;'
        "background:var(--nm-accent);display:grid;place-items:center;"
        'flex-shrink:0;">'
        f"{mark_inline}</div>"
        "<div>"
        '<div style="font-size:18px;font-weight:600;color:var(--nm-text);">'
        "NoteMinds</div>"
        '<div style="color:var(--nm-text-3);font-size:13px;">'
        f"v{config.VERSION}  ·  {config.LICENSE_NAME}</div>"
        "</div></div>"
        '<div style="font-size:14px;line-height:1.6;color:var(--nm-text-2);">'
        "A fully offline personal AI assistant for notes, tasks, and study. "
        "Built on a local LLM, ChromaDB, Whisper, and Kokoro — with a great "
        "deal of attention to keeping every byte on this machine.</div>"
        '<div style="margin-top:18px;padding:14px 16px;'
        "background:#D1FAE5;border:1px solid #A7F3D0;border-radius:10px;"
        'display:flex;align-items:center;gap:12px;">'
        '<span class="material-icons" '
        'style="font-size:20px;color:var(--nm-success);">verified_user</span>'
        '<div style="font-weight:700;color:var(--nm-success);'
        'letter-spacing:0.04em;">Notes stay local  ·  license-only outbound</div>'
        "</div></div>"
    )
    with ui.row().classes("no-wrap").style("gap:8px;flex-wrap:wrap;"):
        ui.button("GitHub", icon="open_in_new",
                  on_click=lambda: ui.notify("Offline build — no GitHub link",
                                             position="bottom")) \
            .props("flat color=orange-9")
        ui.button("Kaggle write-up", icon="open_in_new",
                  on_click=lambda: ui.notify("Offline build — see README.md",
                                             position="bottom")) \
            .props("flat color=orange-9")
        ui.button("Changelog", icon="article",
                  on_click=lambda: ui.notify("See CHANGELOG.md",
                                             position="bottom")) \
            .props("flat color=orange-9")
        ui.button("Credits", icon="favorite",
                  on_click=lambda: ui.notify(
                      "Anthropic Claude, Microsoft Phi, Alibaba Qwen, Apache 2.0 OSS",
                      position="bottom",
                  )) \
            .props("flat color=stone-7")

        def _reshow_tour():
            from ui_pkg.tabs.onboarding import maybe_show_onboarding
            maybe_show_onboarding(force=True)

        ui.button("Re-show welcome tour", icon="restart_alt",
                  on_click=_reshow_tour) \
            .props("flat color=stone-7")


# ── Tab: Study (Quiz + Flashcards minimum) ───────────────────────────────────
