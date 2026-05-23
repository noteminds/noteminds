"""
Tab: import_. Extracted from app.py.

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




def build_import_tab():
    """Demo-aware wrapper. Import is fully locked in demo mode."""
    container = ui.column().classes("w-full").style("gap:0;")

    def _render():
        container.clear()
        with container:
            if _shared.is_demo():
                demo_lock_card(
                    "Bulk import",
                    "Importing files would write to your local note store. "
                    "Activate a license to ingest your own notes.",
                )
            else:
                _build_import_tab_body()

    _shared.register_license_observer(_render)
    _render()


def _build_import_tab_body():
    """Bulk-import notes from one or more .txt files.

    Each uploaded file is split on blank-line boundaries; every chunk runs
    through the full pipeline:
      - Mnemo categorizes + prioritizes + extracts tasks/people/dates
      - vector_store stores the structured note
      - schedule_manager auto-creates calendar events for time-sensitive notes
      - function_calling.create_task adds extracted action items to tasks.json
    """
    import function_calling

    state = {"lock": None, "totals": {
        "files": 0, "notes": 0, "tasks": 0,
        "events": 0, "people": 0, "categories": {},
    }}

    # ── PageHead ──
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Import notes</div>'
                '<div class="nm-page-head__sub">Drop one or more <code>.txt</code> '
                "files. Each blank-line-separated chunk becomes a note; Mnemo "
                "categorizes it, extracts tasks &amp; dates, and routes everything "
                "into Notes, Tasks, and Schedule automatically.</div>"
            )
        with ui.element("div").classes("nm-page-head__actions"):
            ui.html(
                '<span class="nm-badge nm-badge--neutral">'
                '<span class="material-icons" style="font-size:10px;'
                'vertical-align:-1px;">lock</span> Local only</span>'
            )

    # ── Upload drop-zone ──
    with ui.element("div").style(
        "min-height:200px;border:2px dashed var(--nm-border-strong);"
        "border-radius:14px;display:flex;flex-direction:column;"
        "align-items:center;justify-content:center;text-align:center;"
        "padding:24px;background:var(--nm-bg-soft);margin-bottom:16px;"
    ):
        ui.html(
            '<span class="material-icons" '
            'style="font-size:48px;color:var(--nm-text-3);opacity:0.5;">'
            "upload_file</span>"
            '<div style="font-size:18px;font-weight:600;margin-top:12px;'
            'color:var(--nm-text);">Drop .txt files here</div>'
            '<div style="color:var(--nm-text-3);font-size:13px;'
            'margin-top:4px;">or click below — multiple files OK · '
            "split on blank lines</div>"
        )
        upload_widget = ui.upload(
            label="Choose .txt files",
            multiple=True,
            on_upload=lambda e: _handle_file(e),
            auto_upload=True,
            max_file_size=5_000_000,
        ).props("accept='.txt,text/plain' flat").classes("mt-3").style(
            "max-width:240px;"
        )

    # ── Session totals + live progress ──
    with ui.element("div").classes("nm-card").style(
        "padding:16px;margin-bottom:16px;"
    ):
        ui.html(
            '<div style="font-size:10px;color:var(--nm-text-3);'
            "text-transform:uppercase;letter-spacing:0.08em;"
            'font-weight:600;">Session totals</div>'
        )
        stats_html = ui.html("")
        progress_html = ui.html("")

    # ── Recent imports list ──
    ui.html(
        '<div style="font-size:10px;color:var(--nm-text-3);'
        "text-transform:uppercase;letter-spacing:0.08em;"
        'font-weight:600;margin-bottom:6px;">Imported in this session</div>'
    )
    recent_card = ui.element("div").classes("nm-card").style(
        "padding:0;overflow:hidden;"
    )
    with recent_card:
        empty_state = ui.html(
            '<div style="padding:24px;text-align:center;'
            'color:var(--nm-text-3);font-size:13px;">'
            "No imports yet — drop a .txt file above to get started.</div>"
        )

    def _render_stats():
        t = state["totals"]
        tiles = ""
        for label, value in [
            ("FILES", t["files"]), ("NOTES", t["notes"]),
            ("TASKS", t["tasks"]), ("EVENTS", t["events"]),
            ("PEOPLE", t["people"]),
        ]:
            tiles += (
                '<div><strong style="font-size:18px;display:block;">'
                f"{value}</strong>"
                '<span style="color:var(--nm-text-3);font-size:11px;">'
                f"{label}</span></div>"
            )

        # Full category counter: all 14 backend categories, ordered by count desc
        # then by config order. Categories with 0 notes are dimmed but visible.
        cats = t["categories"]
        used_cats = sum(1 for c in config.NOTE_CATEGORIES if cats.get(c, 0) > 0)
        ordered = sorted(
            config.NOTE_CATEGORIES,
            key=lambda c: (-cats.get(c, 0), config.NOTE_CATEGORIES.index(c)),
        )
        chips = ""
        for c in ordered:
            n = cats.get(c, 0)
            label = config.CATEGORY_LABELS.get(c, c)
            nm_class = _cat_class(c)
            active = n > 0
            opacity = "1" if active else "0.45"
            weight = "700" if active else "500"
            chips += (
                f'<span class="nm-badge nm-cat--{nm_class}" '
                f'style="border-radius:999px;padding:4px 10px;font-size:12px;'
                f'font-weight:{weight};display:inline-flex;align-items:center;'
                f'gap:6px;opacity:{opacity};">'
                f'<span>{_html_escape(label)}</span>'
                f'<span style="background:rgba(0,0,0,0.18);border-radius:999px;'
                f'padding:0 7px;min-width:18px;text-align:center;'
                f'font-variant-numeric:tabular-nums;">{n}</span>'
                f'</span>'
            )

        stats_html.set_content(
            '<div style="margin-top:10px;display:grid;'
            'grid-template-columns:repeat(5, 1fr);gap:12px;font-size:13px;">'
            + tiles + "</div>"
            '<div style="margin-top:16px;padding-top:14px;'
            'border-top:1px solid var(--nm-border);">'
            '<div style="display:flex;align-items:baseline;'
            'justify-content:space-between;margin-bottom:10px;">'
            '<div style="font-size:10px;color:var(--nm-text-3);'
            'text-transform:uppercase;letter-spacing:0.08em;'
            'font-weight:600;">By category</div>'
            '<div style="font-size:11px;color:var(--nm-text-3);'
            'font-variant-numeric:tabular-nums;">'
            f'{used_cats} / {len(config.NOTE_CATEGORIES)} used'
            '</div></div>'
            '<div style="display:flex;flex-wrap:wrap;gap:6px;">'
            + chips +
            '</div></div>'
        )

    _render_stats()

    def _add_result_row(filename: str, result: dict, task_count: int):
        cat = result.get("category", "reference")
        summary = result.get("summary") or "(no summary)"
        n_events = len(result.get("scheduled_events") or [])
        bits = []
        if task_count:
            bits.append(f"{task_count} task" + ("s" if task_count > 1 else ""))
        if n_events:
            bits.append(f"{n_events} event" + ("s" if n_events > 1 else ""))
        suffix = (" · " + ", ".join(bits)) if bits else ""

        empty_state.style("display: none;")
        with recent_card:
            row = ui.row().classes("w-full no-wrap items-center").style(
                "gap:12px;padding:12px 16px;"
                "border-top:1px solid var(--nm-border);"
            )
        try:
            row.move(recent_card, target_index=0)
        except Exception:
            pass
        with row:
            ui.html(
                f'<span class="nm-badge nm-cat--{_cat_class(cat)}" '
                'style="border-radius:999px;padding:2px 10px;font-size:11px;'
                'font-weight:600;text-transform:uppercase;'
                f'letter-spacing:0.06em;">{cat}</span>'
                '<div style="flex:1;min-width:0;">'
                '<div style="font-weight:500;font-size:13.5px;'
                'overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">'
                + _html_escape(summary) + "</div>"
                '<div style="font-size:11px;color:var(--nm-text-3);'
                'margin-top:2px;">'
                + _html_escape(filename) + _html_escape(suffix) + "</div>"
                "</div>"
            )

    def _split_chunks(text: str) -> list:
        """Split file content into separate notes by blank-line boundaries.
        Skip empty fragments and fragments shorter than 8 chars."""
        import re
        chunks = re.split(r"\n\s*\n+", text)
        return [c.strip() for c in chunks if c.strip() and len(c.strip()) > 8]

    async def _handle_file(e):
        if state["lock"] is None:
            state["lock"] = asyncio.Lock()
        async with state["lock"]:
            await _process_one_file(e)

    async def _process_one_file(e):
        try:
            if hasattr(e, 'file') and e.file is not None:
                filename = e.file.name
                data = await e.file.read()
            else:
                filename = getattr(e, "name", "upload.txt")
                data = e.content.read()
                if not data:
                    fobj = getattr(e.content, "file", None)
                    if fobj is not None:
                        try:
                            fobj.seek(0)
                        except Exception:
                            pass
                        data = fobj.read()
            try:
                raw_text = data.decode("utf-8")
            except UnicodeDecodeError:
                raw_text = data.decode("utf-8", errors="replace")

            chunks = _split_chunks(raw_text)
            if not chunks:
                ui.notify(f"{filename}: nothing to import", position="bottom")
                return

            ui.notify(
                f"{filename}: {len(chunks)} notes detected — processing…",
                position="bottom",
            )
            state["totals"]["files"] += 1
            file_tasks = file_events = 0

            for idx, chunk in enumerate(chunks, 1):
                preview = chunk.replace("\n", " ")[:60]
                progress_html.set_content(
                    '<div style="margin-top:8px;font-size:12px;'
                    'color:var(--nm-text-3);">'
                    '<span class="nm-pulse-dot"></span> '
                    + _html_escape(filename) + f" — {idx}/{len(chunks)}: "
                    + _html_escape(preview) + "…</div>"
                )
                try:
                    result = await asyncio.to_thread(
                        note_pipeline.process_note,
                        chunk, "import", _shared.model_generate, _shared._vector_store,
                        None, filename, "",
                    )
                except Exception as ex:
                    print(f"Import: process_note failed on chunk {idx}: {ex}")
                    continue

                privacy_monitor.increment("local_inference_calls")
                privacy_monitor.increment("notes_processed")

                # Auto-create tasks from the extracted action items
                task_titles = [
                    t for t in (result.get("tasks") or [])
                    if t and len(t) > 2
                ]
                tasks_made = 0
                for t_title in task_titles[:10]:
                    try:
                        function_calling.create_task(
                            title=t_title[:80],
                            priority=result.get("priority", "medium"),
                            description=result.get("summary", "")[:200],
                            category=result.get("category", ""),
                            _vector_store=_shared._vector_store,
                        )
                        tasks_made += 1
                    except Exception as ex:
                        print(f"Import: create_task failed: {ex}")

                events_made = len(result.get("scheduled_events") or [])

                state["totals"]["notes"] += 1
                state["totals"]["tasks"] += tasks_made
                state["totals"]["events"] += events_made
                state["totals"]["people"] += len(result.get("people") or [])
                cat = result.get("category", "reference")
                state["totals"]["categories"][cat] = (
                    state["totals"]["categories"].get(cat, 0) + 1
                )
                file_tasks += tasks_made
                file_events += events_made

                result.setdefault("raw", chunk)
                _add_result_row(filename, result, tasks_made)
                _render_stats()

            progress_html.set_content(
                '<div style="margin-top:8px;font-size:12px;'
                'color:var(--nm-success);font-weight:600;">Done — '
                + _html_escape(filename)
                + f": {len(chunks)} notes, {file_tasks} tasks, "
                f"{file_events} events</div>"
            )
            ui.notify(
                f"Imported {len(chunks)} notes from {filename}",
                position="bottom",
            )

            if _shared._GRAPH_REBUILD_HOOK:
                try:
                    _shared._GRAPH_REBUILD_HOOK()
                except Exception:
                    pass
        except Exception as ex:
            ui.notify(f"Import failed: {ex}", type="negative", position="bottom")
            progress_html.set_content(
                '<div style="margin-top:8px;font-size:12px;color:#B91C1C;">'
                "Import failed: " + _html_escape(str(ex)) + "</div>"
            )
        finally:
            try:
                upload_widget.reset()
            except Exception:
                pass


# ── Tab: Knowledge Graph (mindmap) ───────────────────────────────────────────
