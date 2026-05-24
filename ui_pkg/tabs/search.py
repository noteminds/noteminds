"""
Tab: search. Extracted from app.py.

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
)
from ui_pkg.state import _graph_click_state, _voice_command_state




def build_search_tab():
    """Port of design_handoff_noteminds_v1/prototype/tabs/search.jsx.

    Live semantic search across vector_store with a relevance slider bound to
    the cosine-distance cutoff. Results grouped by category, query highlight,
    grouped-collapsible sections."""
    # State held in a dict so closures can mutate it without `nonlocal`.
    state = {"threshold": 1.3, "expanded": {}, "last_query": "", "raw": []}

    # ── PageHead with relevance slider on the right ──
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Search your notes</div>'
                '<div class="nm-page-head__sub">Semantic recall across every '
                "note, powered by a local all-MiniLM-L6-v2 embedding model.</div>"
            )
        with ui.element("div").classes("nm-page-head__actions"):
            with ui.row().classes("no-wrap items-center").style(
                "gap:8px; padding:6px 12px; background:var(--nm-bg-elev); "
                "border:1px solid var(--nm-border); border-radius:10px;"
            ):
                ui.html(
                    '<span style="font-size:11px;color:var(--nm-text-3);'
                    "text-transform:uppercase;letter-spacing:0.06em;"
                    'font-weight:600;">Relevance</span>'
                )
                threshold_slider = (
                    ui.slider(min=0.3, max=2.0, step=0.1, value=1.3)
                    .props("dense color=orange-9")
                    .style("width:100px;")
                )
                threshold_label = ui.html(
                    '<span class="nm-mono" style="font-size:11px;'
                    'color:var(--nm-text-2);min-width:26px;">1.3</span>'
                )

    # ── Search input with leading icon ──
    with ui.element("div").style("position:relative; width:100%;"):
        ui.html(
            '<span class="material-icons" style="position:absolute;'
            "left:14px;top:50%;transform:translateY(-50%);"
            'color:var(--nm-text-3);font-size:18px;pointer-events:none;'
            'z-index:1;">search</span>'
        )
        query_input = (
            ui.input(placeholder="Try: roadmap, anna, kaggle, gemma…")
            .props("borderless dense")
            .classes("w-full")
            .style(
                "height:48px; font-size:15px; padding:0 14px 0 42px;"
                "background:var(--nm-bg-elev);"
                "border:1px solid var(--nm-border-strong);"
                "border-radius:var(--nm-radius-sm);"
            )
        )

    # ── Counter row ──
    counter_html = ui.html(
        '<div style="display:flex;justify-content:space-between;'
        "align-items:center;color:var(--nm-text-3);font-size:12px;"
        'width:100%;">'
        '<span>Type to search — results appear below.</span>'
        '<span>Sorted by cosine distance (lower = closer)</span>'
        '</div>'
    )

    # ── Results region ──
    results_wrap = ui.column().classes("w-full").style("gap:14px;")
    empty_state = ui.html("").style("display:none;")

    # ── Helpers ──
    def _esc(s: str) -> str:
        import html as _h
        return _h.escape(s or "")

    def _highlight(snippet: str, q: str) -> str:
        """Render snippet with **bold** preserved and query terms wrapped in
        <mark>. Everything else escaped."""
        import re
        out_parts = []
        # Split on bold markers, keeping them
        parts = re.split(r"(\*\*[^*]+\*\*)", snippet or "")
        for p in parts:
            if p.startswith("**") and p.endswith("**"):
                out_parts.append(
                    f'<strong style="font-weight:600">'
                    f'{_esc(p[2:-2])}</strong>'
                )
                continue
            esc = _esc(p)
            if q:
                pat = re.compile(
                    r"(" + re.escape(_esc(q)) + r")", re.IGNORECASE
                )
                esc = pat.sub(
                    r'<mark style="background:rgba(201,100,66,0.18);'
                    r"color:var(--nm-text);padding:0 2px;"
                    r'border-radius:3px;">\1</mark>',
                    esc,
                )
            out_parts.append(esc)
        return "".join(out_parts)

    def _short_ts(meta: dict) -> str:
        from datetime import datetime
        iso = meta.get("created_at") or meta.get("timestamp") or ""
        try:
            return datetime.fromisoformat(iso).strftime("%b %d")
        except Exception:
            return ""

    def _render_empty(message_title: str, hint: str, example: str = ""):
        results_wrap.clear()
        with results_wrap:
            ui.html(
                '<div class="nm-empty">'
                '<div class="nm-empty__icon">'
                '<span class="material-icons" style="font-size:44px;">'
                "search</span></div>"
                f'<div class="nm-empty__title">{_esc(message_title)}</div>'
                f'<div class="nm-empty__hint">{_esc(hint)}</div>'
                + (
                    f'<div class="nm-empty__example">"{_esc(example)}"</div>'
                    if example
                    else ""
                )
                + "</div>"
            )

    def _toggle_group(cat: str):
        state["expanded"][cat] = not state["expanded"].get(cat, True)
        _rerender()

    # Category display order matches the prototype.
    ORDER = ["meeting", "reference", "task", "idea", "study", "personal"]

    def _rerender():
        """Filter raw results by the current threshold and re-build the grouped
        DOM. Called whenever threshold changes or fresh results arrive."""
        threshold = state["threshold"]
        q = state["last_query"]
        kept = [
            (doc, meta, dist)
            for (doc, meta, dist) in state["raw"]
            if dist is not None and dist <= threshold
        ]
        # Group by prototype-slot category
        groups: dict[str, list] = {}
        for doc, meta, dist in kept:
            cat_raw = meta.get("category", "reference")
            slot = _cat_class(cat_raw)
            groups.setdefault(slot, []).append((doc, meta, dist, cat_raw))
        # Sort each group by distance ascending
        for slot in groups:
            groups[slot].sort(key=lambda t: t[2])

        # Update counter
        total = len(kept)
        ngroups = len(groups)
        counter_html.set_content(
            '<div style="display:flex;justify-content:space-between;'
            "align-items:center;color:var(--nm-text-3);font-size:12px;"
            'width:100%;">'
            f'<span><strong style="color:var(--nm-text-2)">{total}</strong> '
            f'result{"" if total == 1 else "s"} across '
            f'<strong style="color:var(--nm-text-2)">{ngroups}</strong> '
            f'categor{"y" if ngroups == 1 else "ies"}</span>'
            '<span>Sorted by cosine distance (lower = closer)</span>'
            '</div>'
        )

        results_wrap.clear()
        if not q:
            # Zero-notes branch: typing a query into an empty store can only
            # ever return nothing — surface that up-front and offer a one-click
            # jump to Add Note instead of the generic "type to search" hint.
            note_count = 0
            try:
                vs = _shared._vector_store
                if vs is not None:
                    note_count = vs.notes_col.count()
            except Exception:
                # Count failure is non-fatal — fall through to the normal hint.
                note_count = -1
            with results_wrap:
                if note_count == 0:
                    with ui.element("div").classes("nm-empty"):
                        ui.html(
                            '<div class="nm-empty__icon">'
                            '<span class="material-icons" '
                            'style="font-size:44px;">note_add</span></div>'
                            '<div class="nm-empty__title">'
                            "No notes yet</div>"
                            '<div class="nm-empty__hint">Add a few notes '
                            "first — Mnemo searches semantically across "
                            "your own writing, so the store needs content "
                            "to look through.</div>"
                        )
                        def _go_add():
                            cb = getattr(_shared, "_activate_tab", None)
                            if callable(cb):
                                cb("Add Note")
                        ui.button("Add your first note",
                                  icon="note_add",
                                  on_click=_go_add) \
                            .props("color=orange-9 unelevated") \
                            .style("margin-top:14px;")
                else:
                    ui.html(
                        '<div class="nm-empty">'
                        '<div class="nm-empty__icon">'
                        '<span class="material-icons" '
                        'style="font-size:44px;">search</span></div>'
                        '<div class="nm-empty__title">'
                        "Search your notes</div>"
                        '<div class="nm-empty__hint">Type any keyword '
                        "above. Mnemo finds semantically similar notes "
                        "locally — no cloud lookups.</div>"
                        '<div class="nm-empty__example">"q3 roadmap" · '
                        '"anna" · "kaggle"</div>'
                        "</div>"
                    )
            return
        if not kept:
            _render_empty(
                "No matches under that threshold",
                "Try a different query, or raise the relevance slider.",
                q,
            )
            return

        for slot in ORDER:
            if slot not in groups:
                continue
            rs = groups[slot]
            is_open = state["expanded"].get(slot, True)
            chevron = "expand_more" if is_open else "chevron_right"
            with results_wrap:
                # Group header (button)
                header = ui.element("div").style("width:100%;")
                with header:
                    btn = ui.button().props("flat dense").style(
                        "width:100%; padding:8px 4px; background:transparent;"
                        "border:0; cursor:pointer; justify-content:flex-start;"
                    )
                    with btn:
                        ui.html(
                            '<div style="display:flex;align-items:center;'
                            'gap:10px;text-transform:none;">'
                            f'<span class="material-icons" '
                            f'style="font-size:14px;color:var(--nm-text-3);">'
                            f'{chevron}</span>'
                            f'<span class="nm-badge nm-cat--{slot}" '
                            f'style="text-transform:uppercase;'
                            'letter-spacing:0.06em;font-size:10px;">'
                            f'{_esc(slot)}</span>'
                            f'<span style="font-size:12px;'
                            f'color:var(--nm-text-3);">{len(rs)} result'
                            f'{"" if len(rs) == 1 else "s"}</span>'
                            '</div>'
                        )
                    btn.on("click", lambda s=slot: _toggle_group(s))

                if is_open:
                    body = ui.column().classes("w-full").style(
                        "gap:8px; padding-left:24px; box-sizing:border-box;"
                    )
                    with body:
                        for doc, meta, dist, cat_raw in rs:
                            title = (
                                meta.get("source_title")
                                or meta.get("summary")
                                or (doc or "")[:60]
                            )
                            ts = _short_ts(meta)
                            snippet = (doc or "")[:280]
                            with ui.element("div").classes("nm-card").style(
                                "padding:14px 16px;"
                            ):
                                ui.html(
                                    '<div style="display:flex;align-items:baseline;'
                                    'gap:8px;margin-bottom:4px;">'
                                    f'<div style="font-weight:600;font-size:14px;">'
                                    f'{_esc(title)}</div>'
                                    '<span style="flex:1;"></span>'
                                    '<span class="nm-badge nm-badge--neutral nm-mono">'
                                    f'{dist:.2f}</span>'
                                    f'<span style="color:var(--nm-text-3);'
                                    f'font-size:11px;">{_esc(ts)}</span>'
                                    '</div>'
                                    '<div style="color:var(--nm-text-2);'
                                    'font-size:13px;line-height:1.55;">'
                                    f'{_highlight(snippet, q)}'
                                    f'{"…" if len(doc or "") > 280 else ""}'
                                    '</div>'
                                )

    async def _do_search(q: str):
        """Run the embedding query, store raw results, render."""
        try:
            res = await asyncio.to_thread(_shared._vector_store.search, q, 24)
        except Exception as e:
            notify_error("Search ran into an error. Try a simpler query, "
                         "or restart NoteMinds if it keeps happening.", e)
            return
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        distances = res.get("distances", [[]])[0]
        state["raw"] = list(zip(docs, metas, distances))
        _rerender()

    # ── Wiring ──
    def _on_threshold(_e=None):
        v = float(threshold_slider.value or 1.3)
        state["threshold"] = v
        threshold_label.set_content(
            '<span class="nm-mono" style="font-size:11px;'
            'color:var(--nm-text-2);min-width:26px;">'
            f'{v:.1f}</span>'
        )
        _rerender()

    threshold_slider.on("update:model-value", _on_threshold)

    # Debounce input via small timer
    search_state = {"timer": None}

    def _extract_value(e) -> str:
        """Quasar fires `update:model-value` with the new value in e.args
        BEFORE NiceGUI syncs query_input.value, so reading widget.value
        synchronously gives the previous keystroke. Pull from the event."""
        if e is None:
            return (query_input.value or "").strip()
        arg = getattr(e, "args", None)
        if isinstance(arg, str):
            return arg.strip()
        # Some Quasar events wrap the value: { args: { value: "..." } }
        if isinstance(arg, dict):
            v = arg.get("value") or arg.get("text") or arg.get("model")
            if isinstance(v, str):
                return v.strip()
        return (query_input.value or "").strip()

    def _on_query(e=None):
        q = _extract_value(e)
        # Sync the widget so other reads stay consistent
        query_input.value = q
        state["last_query"] = q
        if search_state["timer"]:
            try:
                search_state["timer"].cancel()
            except Exception:
                pass
            search_state["timer"] = None
        if not q:
            _rerender()
            return

        def _fire():
            asyncio.create_task(_do_search(q))

        search_state["timer"] = ui.timer(0.25, _fire, once=True)

    query_input.on("update:model-value", _on_query)
    query_input.on("keydown.enter", lambda e=None: asyncio.create_task(
        _do_search(_extract_value(e))
    ))

    # Initial render: empty-state hint
    _rerender()


# ── Tab: Tasks ───────────────────────────────────────────────────────────────
