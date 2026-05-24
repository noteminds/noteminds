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




# Map dispatcher source-tag → human label shown in chips and rows.
# Keep keys in sync with the `"source"` field set by each importer module
# (apple_notes -> "apple_notes", markdown_import -> "markdown",
#  google_keep -> "google_keep"; bare-text fallback uses "text").
_SOURCE_LABELS = {
    "apple_notes": "Apple Notes",
    "markdown": "Markdown",
    "google_keep": "Google Keep",
    "text": "Plain text",
}


def _source_label(key: str) -> str:
    return _SOURCE_LABELS.get(key, key.replace("_", " ").title())


# Per-source export instructions. Order is the order they appear in the UI
# (Apple first since it's the most-requested; Obsidian last because power
# users already know how to copy a vault folder).
_SOURCE_INSTRUCTIONS = [
    {
        "key": "apple_notes",
        "label": "Apple Notes",
        "icon": "phone_iphone",
        "format": ".txt or .md",
        "steps": [
            "On iPhone: open a note → Share → Copy → paste into Files / "
            "AirDrop a .txt to your PC.",
            "On Mac (Tahoe+): File → Export as Markdown… for one note, "
            "or select many notes and Export All as Markdown.",
            "For a full account dump there's no first-party bulk export — "
            "use a tool like Exporter.app or copy the iCloud Notes folder.",
        ],
    },
    {
        "key": "google_keep",
        "label": "Google Keep",
        "icon": "lightbulb",
        "format": ".json (Takeout)",
        "steps": [
            "Go to takeout.google.com and click \"Deselect all\".",
            "Scroll to \"Keep\" and check it → Next step → Create export.",
            "Download the .zip — drop it here as-is, no need to unpack.",
        ],
    },
    {
        "key": "obsidian",
        "label": "Obsidian",
        "icon": "hub",
        "format": ".md files or .zip",
        "steps": [
            "In your vault folder on disk, select the .md files you want.",
            "Drop them here directly, or zip the whole vault and drop the .zip.",
            "Wikilinks ([[Page]]) and YAML frontmatter are preserved as tags.",
        ],
    },
    {
        "key": "notion",
        "label": "Notion",
        "icon": "description",
        "format": ".md (Notion export)",
        "steps": [
            "Workspace settings → Settings → Export all workspace content.",
            "Pick \"Markdown & CSV\" as the format → Export.",
            "Drop the resulting .zip here — Notion's callout / column blocks "
            "are stripped to plain text automatically.",
        ],
    },
]


def _build_source_picker():
    """Expandable per-source export instructions. Sits between PageHead and
    the drop zone so a user who doesn't yet know how to get their notes out
    of the source app can find the recipe without leaving NoteMinds."""
    with ui.expansion(
        "How to export from Apple Notes / Keep / Obsidian / Notion",
        icon="info_outline",
    ).classes("w-full").props("dense").style(
        "margin-bottom:16px;border:1px solid var(--nm-border);"
        "border-radius:12px;background:var(--nm-bg-elev);"
    ):
        with ui.element("div").style(
            "display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));"
            "gap:12px;padding:14px 16px 16px;"
        ):
            for src in _SOURCE_INSTRUCTIONS:
                steps_html = "".join(
                    f'<li style="margin-bottom:4px;">{_html_escape(s)}</li>'
                    for s in src["steps"]
                )
                ui.html(
                    '<div style="border:1px solid var(--nm-border);'
                    "border-radius:10px;padding:12px 14px;background:var(--nm-bg);"
                    'display:flex;flex-direction:column;gap:8px;">'
                    '<div style="display:flex;align-items:center;gap:8px;">'
                    '<span class="material-icons" '
                    'style="font-size:18px;color:var(--nm-accent);">'
                    f'{_html_escape(src["icon"])}</span>'
                    '<div style="font-weight:600;font-size:13.5px;'
                    f'color:var(--nm-text);">{_html_escape(src["label"])}'
                    '</div>'
                    '<span class="nm-badge nm-badge--neutral" '
                    'style="margin-left:auto;font-size:10.5px;padding:1px 8px;'
                    f'border-radius:999px;">{_html_escape(src["format"])}</span>'
                    '</div>'
                    '<ol style="margin:0;padding-left:18px;font-size:12px;'
                    'color:var(--nm-text-2);line-height:1.55;">'
                    f'{steps_html}</ol></div>'
                )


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
    """Bulk-import notes from Apple Notes / Google Keep / Obsidian / Notion.

    Files (.txt / .md / .json / .zip) are routed through importers.dispatcher,
    which auto-detects the source format and produces a list of normalized
    note dicts. Each note's raw text then runs through the full pipeline:
      - Mnemo categorizes + prioritizes + extracts tasks/people/dates
      - vector_store stores the structured note
      - schedule_manager auto-creates calendar events for time-sensitive notes
      - function_calling.create_task adds extracted action items to tasks.json
    """
    import function_calling
    import tempfile
    from importers import dispatcher as _import_dispatcher

    state = {"lock": None, "totals": {
        "files": 0, "notes": 0, "tasks": 0,
        "events": 0, "people": 0, "categories": {}, "sources": {},
    }}

    # ── PageHead ──
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Import notes</div>'
                '<div class="nm-page-head__sub">Bring your existing notes from '
                "Apple Notes, Google Keep, Obsidian, or Notion. Drop the "
                "exported files below — Mnemo categorizes each note, extracts "
                "tasks &amp; dates, and routes everything into Notes, Tasks, "
                "and Schedule automatically.</div>"
            )
        with ui.element("div").classes("nm-page-head__actions"):
            ui.html(
                '<span class="nm-badge nm-badge--neutral">'
                '<span class="material-icons" style="font-size:10px;'
                'vertical-align:-1px;">lock</span> Local only</span>'
            )

    # ── Source-picker (export instructions per app) ──
    _build_source_picker()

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
            'color:var(--nm-text);">Drop .txt / .md / .json / .zip here</div>'
            '<div style="color:var(--nm-text-3);font-size:13px;'
            'margin-top:4px;">Apple Notes export · Keep Takeout · '
            "Obsidian vault · Notion .md export — multiple files OK</div>"
        )
        upload_widget = ui.upload(
            label="Choose files",
            multiple=True,
            on_upload=lambda e: _handle_file(e),
            auto_upload=True,
            max_file_size=50_000_000,
        ).props(
            "accept='.txt,.md,.json,.zip,text/plain,text/markdown,"
            "application/json,application/zip' flat"
        ).classes("mt-3").style("max-width:240px;")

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

        srcs = t["sources"]
        src_chips = ""
        for src_key, n in sorted(srcs.items(), key=lambda kv: -kv[1]):
            src_chips += (
                '<span class="nm-badge nm-badge--neutral" '
                'style="border-radius:999px;padding:4px 10px;font-size:12px;'
                'font-weight:600;display:inline-flex;align-items:center;'
                'gap:6px;">'
                f'<span>{_html_escape(_source_label(src_key))}</span>'
                '<span style="background:rgba(0,0,0,0.18);border-radius:999px;'
                'padding:0 7px;min-width:18px;text-align:center;'
                f'font-variant-numeric:tabular-nums;">{n}</span></span>'
            )
        sources_block = (
            '<div style="margin-top:14px;padding-top:14px;'
            'border-top:1px solid var(--nm-border);">'
            '<div style="font-size:10px;color:var(--nm-text-3);'
            'text-transform:uppercase;letter-spacing:0.08em;'
            'font-weight:600;margin-bottom:8px;">By source</div>'
            '<div style="display:flex;flex-wrap:wrap;gap:6px;">'
            + src_chips + '</div></div>'
        ) if src_chips else ""

        stats_html.set_content(
            '<div style="margin-top:10px;display:grid;'
            'grid-template-columns:repeat(5, 1fr);gap:12px;font-size:13px;">'
            + tiles + "</div>"
            + sources_block +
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

    def _add_result_row(filename: str, source: str, result: dict, task_count: int):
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
                f'<span class="nm-badge nm-badge--neutral" '
                'style="border-radius:999px;padding:2px 10px;font-size:11px;'
                'font-weight:500;">'
                f'{_html_escape(_source_label(source))}</span>'
                '<div style="flex:1;min-width:0;">'
                '<div style="font-weight:500;font-size:13.5px;'
                'overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">'
                + _html_escape(summary) + "</div>"
                '<div style="font-size:11px;color:var(--nm-text-3);'
                'margin-top:2px;">'
                + _html_escape(filename) + _html_escape(suffix) + "</div>"
                "</div>"
            )

    async def _handle_file(e):
        if state["lock"] is None:
            state["lock"] = asyncio.Lock()
        async with state["lock"]:
            await _process_one_file(e)

    async def _process_one_file(e):
        tmp_path: Optional[Path] = None
        try:
            # NiceGUI passes either e.file (UploadFile) or e.content (SpooledTempFile).
            if hasattr(e, 'file') and e.file is not None:
                filename = e.file.name
                data = await e.file.read()
            else:
                filename = getattr(e, "name", "upload.bin")
                data = e.content.read()
                if not data:
                    fobj = getattr(e.content, "file", None)
                    if fobj is not None:
                        try:
                            fobj.seek(0)
                        except Exception:
                            pass
                        data = fobj.read()

            # The dispatcher expects a real path on disk (it uses suffix +
            # zipfile.extractall for archives). Write the upload to a temp
            # file with the original suffix preserved so routing works.
            suffix = Path(filename).suffix or ".txt"
            with tempfile.NamedTemporaryFile(
                delete=False, suffix=suffix
            ) as tf:
                tf.write(data)
                tmp_path = Path(tf.name)

            ui.notify(
                f"{filename}: parsing…", position="bottom",
            )
            parsed_notes = await asyncio.to_thread(
                _import_dispatcher.parse_file,
                tmp_path, _shared.model_generate,
            )
            # parsed_notes may contain {"error": ...} sentinels; filter them.
            parsed_notes = [
                n for n in parsed_notes
                if isinstance(n, dict) and n.get("raw", "").strip()
                and not n.get("error")
            ]
            if not parsed_notes:
                ui.notify(
                    f"{filename}: nothing to import "
                    f"(unsupported format or empty file)",
                    position="bottom",
                )
                return

            ui.notify(
                f"{filename}: {len(parsed_notes)} notes detected — processing…",
                position="bottom",
            )
            state["totals"]["files"] += 1
            file_tasks = file_events = file_skipped = 0

            for idx, note in enumerate(parsed_notes, 1):
                source = note.get("source", "text")
                chunk = note["raw"]
                preview = chunk.replace("\n", " ")[:60]
                progress_html.set_content(
                    '<div style="margin-top:8px;font-size:12px;'
                    'color:var(--nm-text-3);">'
                    '<span class="nm-pulse-dot"></span> '
                    + _html_escape(filename)
                    + f" — {idx}/{len(parsed_notes)}: "
                    + _html_escape(preview) + "…</div>"
                )
                try:
                    result = await asyncio.to_thread(
                        note_pipeline.process_note,
                        chunk, "import", _shared.model_generate, _shared._vector_store,
                        None, filename, "",
                    )
                except Exception as ex:
                    print(f"Import: process_note failed on note {idx}: {ex}")
                    file_skipped += 1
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
                state["totals"]["sources"][source] = (
                    state["totals"]["sources"].get(source, 0) + 1
                )
                file_tasks += tasks_made
                file_events += events_made

                result.setdefault("raw", chunk)
                _add_result_row(filename, source, result, tasks_made)
                _render_stats()

            file_imported = len(parsed_notes) - file_skipped
            skipped_line = (
                f", {file_skipped} skipped" if file_skipped else ""
            )
            progress_html.set_content(
                '<div style="margin-top:8px;font-size:12px;'
                'color:var(--nm-success);font-weight:600;">Done — '
                + _html_escape(filename)
                + f": {file_imported} notes, {file_tasks} tasks, "
                f"{file_events} events{skipped_line}</div>"
            )
            if file_skipped:
                notify_error(
                    f"Imported {file_imported} of {len(parsed_notes)} notes "
                    f"from {filename} — {file_skipped} couldn't be processed.",
                )
            else:
                ui.notify(
                    f"Imported {file_imported} notes from {filename}",
                    position="bottom",
                )

            if _shared._GRAPH_REBUILD_HOOK:
                try:
                    _shared._GRAPH_REBUILD_HOOK()
                except Exception:
                    pass
        except Exception as ex:
            notify_error("Import failed. Check the file format "
                         "(.md, .txt, .json, or .zip) and try again.", ex)
            progress_html.set_content(
                '<div style="margin-top:8px;font-size:12px;color:#B91C1C;">'
                "Import failed: " + _html_escape(str(ex)) + "</div>"
            )
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except Exception:
                    pass
            try:
                upload_widget.reset()
            except Exception:
                pass


# ── Tab: Knowledge Graph (mindmap) ───────────────────────────────────────────
