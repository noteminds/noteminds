"""
Tab: add_note. Extracted from app.py.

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
    demo_lock_card,
)
from ui_pkg.state import _graph_click_state, _voice_command_state




def build_add_note_tab():
    """Demo-aware wrapper. In demo mode, render the lock card instead of the
    capture UI; re-render when the license observer fires after activation."""
    container = ui.column().classes("w-full").style("gap:0;")

    def _render():
        container.clear()
        with container:
            if _shared.is_demo():
                demo_lock_card(
                    "Add a note",
                    "Demo mode shows sample notes only. Activate a license "
                    "to capture, edit, and search your own thoughts.",
                )
            else:
                _build_add_note_tab_body()

    _shared.register_license_observer(_render)
    _render()


def _build_add_note_tab_body():
    """Port of design_handoff_noteminds_v1/prototype/tabs/add-note.jsx.

    Wires the existing note_pipeline.process_note + vector_store.add_note /
    delete_note. Sticky bottom Process bar; results prepend (latest first);
    inline pulse-dot "Categorising…" (never ui.notify ongoing)."""
    proc_state = {"busy": False}

    # ── PageHead ──
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Add a note</div>'
                '<div class="nm-page-head__sub">Paste raw text. Mnemo will '
                'categorize, prioritize, extract people and dates, and store it '
                'in ChromaDB for semantic search.</div>'
            )
        with ui.element("div").classes("nm-page-head__actions"):
            clear_btn = ui.button("Clear results", icon="delete") \
                .props("flat color=orange-9")

    # ── Outer column with sticky bottom bar room (prototype: paddingBottom: 76) ──
    with ui.column().classes("w-full").style("gap: 20px; padding-bottom: 76px;"):
        # ── Input card ──
        with ui.element("div").classes("nm-card").style("padding: 16px;"):
            text_area = (
                ui.textarea(
                    placeholder=(
                        "e.g.  Meeting with Anna tomorrow at 3pm about the Q3 roadmap"
                    )
                )
                .props("borderless autogrow")
                .classes("w-full")
                .style("border: 0; padding: 0; min-height: 120px;")
            )
            # Bottom meta row: char count + auto-detect hint · kbd hint
            with ui.row().classes("w-full no-wrap items-center").style(
                "justify-content:space-between; margin-top:12px; padding-top:12px;"
                "border-top:1px dashed var(--nm-border);"
            ):
                char_count = ui.html(
                    '<div style="font-size:11px;color:var(--nm-text-3);'
                    'display:flex;gap:12px;align-items:center;">'
                    '<span><span class="material-icons" style="font-size:11px;'
                    'vertical-align:-1px;">tag</span> 0 chars</span>'
                    '<span>·</span>'
                    '<span>Auto-detect: category, priority, people, dates</span>'
                    '</div>'
                )
                ui.html(
                    '<div style="font-size:11px;color:var(--nm-text-3);">'
                    '<kbd>Ctrl</kbd> + <kbd>Enter</kbd> to process'
                    '</div>'
                )

        # ── Results column + empty state ──
        results_col = ui.column().classes("w-full").style("gap: 12px;")
        empty_state = ui.html(
            '<div class="nm-empty">'
            '<div class="nm-empty__icon">'
            '<span class="material-icons" style="font-size:44px;">post_add</span>'
            '</div>'
            '<div class="nm-empty__title">Capture your first thought</div>'
            '<div class="nm-empty__hint">Paste any thought above. Mnemo '
            'categorises, extracts dates and people, and saves it locally. '
            'Already have notes? Find them in Search or the Graph.</div>'
            '<div class="nm-empty__example">"Lunch with Sam Friday 1pm — '
            'discuss Q4 hiring"</div>'
            '</div>'
        )

    # ── Sticky bottom bar ──
    with ui.row().style(
        "position: sticky; bottom: 0; margin-top: 0; "
        "background: linear-gradient(to top, var(--nm-bg) 70%, rgba(245,244,237,0));"
        "padding: 12px 0; display: flex; justify-content: flex-end; gap: 8px;"
        "z-index: 5; width: 100%;"
    ):
        busy_indicator = ui.html(
            '<span style="align-self:center;color:var(--nm-text-3);font-size:12px;'
            'margin-right:8px;display:flex;align-items:center;gap:6px;">'
            '<span class="nm-pulse-dot"></span> Categorising…'
            '</span>'
        )
        busy_indicator.style("display: none;")
        process_btn = ui.button("Process note", icon="auto_fix_high") \
            .props("color=orange-9")

    # ── Helpers / handlers ──
    def _update_chars():
        n = len(text_area.value or "")
        char_count.set_content(
            '<div style="font-size:11px;color:var(--nm-text-3);'
            'display:flex;gap:12px;align-items:center;">'
            '<span><span class="material-icons" style="font-size:11px;'
            'vertical-align:-1px;">tag</span> ' + str(n) + ' chars</span>'
            '<span>·</span>'
            '<span>Auto-detect: category, priority, people, dates</span>'
            '</div>'
        )

    text_area.on("update:model-value", _update_chars)

    process_btn.bind_enabled_from(
        text_area, "value", backward=lambda v: bool(v and v.strip()),
    )

    def _hide_empty_if_needed():
        empty_state.style("display: none;")

    def _show_empty_if_needed():
        if len([c for c in results_col]) == 0:
            empty_state.style("")

    def _render_card(result: dict):
        """Prepend a result card to results_col. Returns the card element."""
        note_id = result.get("id", "")
        cat = result.get("category", "reference")
        prio = result.get("priority", "medium")
        summary = result.get("summary") or "(no summary)"
        raw = result.get("raw") or ""
        raw_preview = raw[:200] + ("…" if len(raw) > 200 else "")
        people = result.get("people") or []
        dates = result.get("dates") or []
        tags = result.get("tags") or []
        ts = _now_hm_long()

        with results_col:
            card = ui.element("div").classes("nm-card").style("padding: 16px;")
        # Move new card to top
        try:
            card.move(results_col, target_index=0)
        except Exception:
            pass

        with card:
            # Header row: category badge + priority + ts + spacer + Edit / Graph / Delete
            with ui.row().classes("w-full no-wrap items-center").style(
                "gap:8px;margin-bottom:10px;"
            ):
                ui.html(
                    f'<span class="nm-badge nm-cat--{_cat_class(cat)}" '
                    f'style="border-radius:999px;padding:2px 10px;font-size:11px;'
                    f'font-weight:600;text-transform:uppercase;letter-spacing:0.06em;">'
                    f'{cat}</span>'
                )
                ui.html(
                    f'<span class="nm-badge nm-badge--{_PRIO_TO_NM.get(prio, "neutral")}">'
                    f'<span class="material-icons" style="font-size:10px;">'
                    f'local_fire_department</span> {prio}</span>'
                )
                ui.html(
                    f'<span class="nm-badge nm-badge--neutral">'
                    f'<span class="material-icons" style="font-size:10px;">schedule</span> '
                    f'{ts}</span>'
                )
                ui.space()
                # Inline editing is a post-launch feature — disable the button
                # with a tooltip rather than show a toast. Delete + re-capture
                # is the supported flow for now.
                ui.button(icon="edit") \
                    .props("flat dense round size=sm color=stone-7 disable") \
                    .tooltip("Editing comes in a future update — "
                             "delete and re-capture for now")
                ui.button(icon="hub",
                          on_click=lambda nid=note_id: _open_in_graph(nid)) \
                    .props("flat dense round size=sm color=stone-7") \
                    .tooltip("Open in Graph")
                ui.button(icon="delete",
                          on_click=lambda c=card, nid=note_id: _delete(c, nid)) \
                    .props("flat dense round size=sm color=red-7") \
                    .tooltip("Delete")

            ui.html(
                f'<div style="font-weight:600;margin-bottom:4px;">{_html_escape(summary)}</div>'
            )
            ui.html(
                f'<div style="color:var(--nm-text-2);font-size:13px;line-height:1.55;'
                f'margin-bottom:10px;white-space:pre-wrap;">'
                f'{_html_escape(raw_preview)}</div>'
            )
            # Dashed-top structured metadata
            ppl = ", ".join(people[:5]) if people else "—"
            dts = ", ".join(dates[:5]) if dates else "—"
            tgs = " ".join(f"#{t}" for t in tags[:5]) if tags else f"#{cat}"
            ui.html(
                f'<div style="border-top:1px dashed var(--nm-border);'
                f'padding-top:10px;font-size:12px;color:var(--nm-text-2);'
                f'line-height:1.7;">'
                f'<div><strong style="color:var(--nm-text);font-weight:600">People</strong>: {_html_escape(ppl)}</div>'
                f'<div><strong style="color:var(--nm-text);font-weight:600">Dates</strong>: {_html_escape(dts)}</div>'
                f'<div><strong style="color:var(--nm-text);font-weight:600">Tags</strong>: {_html_escape(tgs)}</div>'
                f'</div>'
            )
        return card

    def _delete(card, note_id: str):
        try:
            if note_id:
                _shared._vector_store.delete_note(note_id)
        except Exception as e:
            notify_error("Couldn't delete that note. Try again, or restart "
                         "NoteMinds if it keeps happening.", e)
            return
        card.delete()
        _show_empty_if_needed()
        ui.notify("Deleted", position="bottom")
        # Incrementally drop the node from graph.json, then ask Cytoscape to
        # redraw. Falls back to a full rebuild if the cache is missing.
        try:
            import graph as _graph_mod
            _graph_mod.remove_note_from_graph(note_id)
        except Exception:
            pass
        hook = (_shared._GRAPH_RERENDER_HOOK
                or _shared._GRAPH_REBUILD_HOOK)
        if hook:
            try:
                hook()
            except Exception:
                pass

    def _open_in_graph(note_id: str):
        """Switch the sidebar to Graph, then fit + select the node in
        Cytoscape. The note is already present in graph.json thanks to the
        incremental update in process_note + the rerender after save, so we
        only need a rerender here (cheap) instead of a full rebuild."""
        hook = (_shared._GRAPH_RERENDER_HOOK
                or _shared._GRAPH_REBUILD_HOOK)
        if hook:
            try:
                hook()
            except Exception:
                pass
        nid_json = json.dumps(note_id)
        ui.run_javascript(
            'const btns = document.querySelectorAll(".nm-sidebar__item");'
            'for (const b of btns) {'
            '  if (b.textContent.trim().startsWith("Graph")) { b.click(); break; }'
            '}'
            'setTimeout(() => {'
            f'  if (window.__nmCy) {{'
            f'    const n = window.__nmCy.getElementById({nid_json});'
            f'    if (n && n.length) {{ window.__nmCy.fit(n, 80); n.select(); }}'
            f'  }}'
            '}, 800);'
        )

    async def _process():
        raw = (text_area.value or "").strip()
        if not raw or proc_state["busy"]:
            return
        proc_state["busy"] = True
        process_btn.props("loading disable")
        busy_indicator.style("display: inline-flex;")
        try:
            result = await asyncio.to_thread(
                note_pipeline.process_note,
                raw, "ui", _shared.model_generate, _shared._vector_store, None, "manual entry", "",
            )
            privacy_monitor.increment("local_inference_calls")
            privacy_monitor.increment("notes_processed")
            # Ensure raw text is captured on the result for the card preview
            result.setdefault("raw", raw)
            _hide_empty_if_needed()
            _render_card(result)
            text_area.value = ""
            _update_chars()
            ui.notify("Note saved", position="bottom")
            # note_pipeline.process_note already patched graph.json
            # incrementally — we only need Cytoscape to re-read the cache and
            # redraw. Rerender falls back to a full rebuild internally if the
            # cache is missing (first run).
            hook = (_shared._GRAPH_RERENDER_HOOK
                    or _shared._GRAPH_REBUILD_HOOK)
            if hook:
                try:
                    hook()
                except Exception:
                    pass
        except Exception as e:
            notify_error("Note processing failed — the model may be busy. "
                         "Try again in a moment.", e)
        finally:
            proc_state["busy"] = False
            process_btn.props(remove="loading disable")
            busy_indicator.style("display: none;")

    def _clear_results():
        results_col.clear()
        _show_empty_if_needed()
        ui.notify("Results cleared", position="bottom")

    process_btn.on("click", _process)
    clear_btn.on("click", _clear_results)
    # Ctrl+Enter (and ⌘+Enter on macOS) processes the note
    text_area.on("keydown.ctrl.enter.prevent", _process)
    text_area.on("keydown.meta.enter.prevent", _process)


# ── Tab: Search Notes ────────────────────────────────────────────────────────
