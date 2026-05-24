"""
Tab: tasks. Extracted from app.py.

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
)
from ui_pkg.state import _graph_click_state, _voice_command_state


def __getattr__(name):
    if name in ("_agent", "_vector_store", "_deck", "_GRAPH_REBUILD_HOOK"):
        return getattr(_shared, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")



def build_tasks_tab():
    """Tasks tab with status actions (complete, fail, delete), stats summary
    card at the top, real creation date / category display, and chat-driven
    auto-refresh."""

    def _read_tasks() -> list:
        p = Path(config.TASKS_FILE)
        if not p.exists():
            return []
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _write_tasks(tasks: list):
        Path(config.TASKS_FILE).write_text(
            json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _set_status(task_id: str, status: str):
        tasks = _read_tasks()
        changed = False
        now_iso = None
        from datetime import datetime
        for t in tasks:
            if t.get("id") == task_id:
                # status: "pending" | "done" | "failed"
                t["status"] = status
                t["done"] = (status == "done")  # backward-compat with list_tasks
                if status in ("done", "failed"):
                    t["completed_at"] = datetime.now().isoformat()
                elif "completed_at" in t:
                    del t["completed_at"]
                changed = True
                now_iso = t.get("completed_at")
                break
        if changed:
            _write_tasks(tasks)
        return changed, now_iso

    def _delete(task_id: str):
        tasks = _read_tasks()
        new = [t for t in tasks if t.get("id") != task_id]
        if len(new) != len(tasks):
            _write_tasks(new)
            return True
        return False

    def _stats(tasks: list) -> dict:
        from datetime import datetime, timedelta
        s = {"total": len(tasks), "pending": 0, "done": 0, "failed": 0,
             "high_pending": 0, "done_this_week": 0}
        week_ago = (datetime.now() - timedelta(days=7)).isoformat()
        for t in tasks:
            status = t.get("status") or ("done" if t.get("done") else "pending")
            if status not in ("pending", "done", "failed"):
                status = "pending"
            s[status] = s.get(status, 0) + 1
            if status == "pending" and t.get("priority") == "high":
                s["high_pending"] += 1
            if status == "done" and (t.get("completed_at") or "") >= week_ago:
                s["done_this_week"] += 1
        return s

    # Filter labels: backend uses "pending"/"done"/"failed"; UI shows
    # Open/Done/Skipped per prototype.
    FILTER_LABELS = {
        "all": "All", "pending": "Open", "done": "Done", "failed": "Skipped",
    }

    # ── PageHead with filter + New task ──
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Tasks</div>'
                '<div class="nm-page-head__sub">Surfaced from your notes and '
                "direct entries. SM-2 prioritisation, no cloud sync.</div>"
            )
        with ui.element("div").classes("nm-page-head__actions"):
            filter_select = (
                ui.select(FILTER_LABELS, value="all")
                .props("dense outlined")
                .style("width:140px;")
            )
            new_task_btn = ui.button("New task", icon="add") \
                .props("color=orange-9")

    # ── 5-tile stats grid ──
    with ui.element("div").classes("nm-stats-grid nm-stats-grid--5"):
        stat_total = ui.html("")
        stat_open = ui.html("")
        stat_high = ui.html("")
        stat_due = ui.html("")
        stat_done = ui.html("")

    # ── Task list / empty state region ──
    task_list = ui.column().classes("w-full").style("gap:8px;")

    def _status_of(t):
        return t.get("status") or ("done" if t.get("done") else "pending")

    def _due_soon(due_date: str) -> bool:
        """True if due_date is within the next 7 days (inclusive)."""
        if not due_date:
            return False
        from datetime import datetime, timedelta
        try:
            d = datetime.fromisoformat(due_date[:10])
        except Exception:
            return False
        return d <= datetime.now() + timedelta(days=7)

    def _render_stats(tasks: list):
        from datetime import datetime, timedelta
        n_total = len(tasks)
        n_open = sum(1 for t in tasks if _status_of(t) == "pending")
        n_done = sum(1 for t in tasks if _status_of(t) == "done")
        n_high = sum(1 for t in tasks
                     if _status_of(t) == "pending"
                     and t.get("priority") == "high")
        n_due = sum(1 for t in tasks
                    if _status_of(t) == "pending"
                    and _due_soon(t.get("due_date", "")))
        stat_total.set_content(_graph_stat_tile_html(
            "Total", str(n_total), f"{n_open} open", "checklist"))
        stat_open.set_content(_graph_stat_tile_html(
            "Open", str(n_open),
            "nothing pending" if n_open == 0 else "in progress",
            "schedule", accent=True))
        stat_high.set_content(_graph_stat_tile_html(
            "High priority", str(n_high),
            "all clear" if n_high == 0 else "needs attention",
            "local_fire_department"))
        stat_due.set_content(_graph_stat_tile_html(
            "Due soon", str(n_due),
            "none in 7 days" if n_due == 0 else "within 7 days",
            "notifications"))
        stat_done.set_content(_graph_stat_tile_html(
            "Completed", str(n_done),
            "no completions yet" if n_done == 0 else "great work",
            "check"))

    def _render_row(t: dict):
        tid = t.get("id", "")
        status = _status_of(t)
        priority = t.get("priority", "medium")
        prio_tone = {"high": "danger", "medium": "warn",
                     "low": "neutral"}.get(priority, "neutral")
        title = t.get("title", "") or "(untitled)"
        due_date = t.get("due_date") or ""
        # Compact human due label
        due_label = ""
        if due_date:
            from datetime import datetime, timedelta
            try:
                d = datetime.fromisoformat(due_date[:10]).date()
                today = datetime.now().date()
                if d == today:
                    due_label = "today"
                elif d == today + timedelta(days=1):
                    due_label = "tomorrow"
                else:
                    due_label = d.strftime("%b %d")
            except Exception:
                due_label = due_date[:10]
        cat = t.get("category", "")
        if not cat or cat == "general":
            cat = ""
        # Source line: created date / category
        src_bits = []
        if t.get("created_at"):
            src_bits.append(f"created {t['created_at'][:10]}")
        if cat:
            src_bits.append(cat)
        src_text = " · ".join(src_bits)

        with task_list:
            with ui.element("div").classes("nm-card").style("padding:0;"):
                with ui.row().classes("w-full no-wrap items-center").style(
                    "gap:12px;padding:12px 16px;"
                ):
                    # Checkbox (visual): clickable, toggles done
                    is_done = status == "done"
                    box_bg = (
                        "var(--nm-success)" if is_done else "transparent"
                    )
                    box_border = (
                        "0"
                        if is_done
                        else "1.5px solid var(--nm-border-strong)"
                    )
                    box_inner = (
                        '<span class="material-icons" '
                        'style="font-size:14px;color:white;">check</span>'
                        if is_done else ""
                    )
                    checkbox_btn = ui.button().props("flat dense").style(
                        f"width:22px;height:22px;border-radius:6px;"
                        f"background:{box_bg};border:{box_border};"
                        "padding:0;min-width:22px;min-height:22px;"
                        "flex-shrink:0;"
                    )
                    with checkbox_btn:
                        ui.html(box_inner or "&nbsp;")
                    checkbox_btn.on("click", lambda _e=None, _id=tid,
                                    _new=("pending" if is_done else "done"): (
                        _set_status(_id, _new),
                        ui.notify(f"Marked {_new}", position="bottom"),
                        load_tasks(),
                    ))

                    # Title + meta — flex-1 makes this take all leftover
                    # horizontal space and push the action row to the right.
                    with ui.column().classes("flex-1 min-w-0").style(
                        "gap:4px;flex:1 1 0;min-width:0;"
                    ):
                        title_color = (
                            "var(--nm-text-3)" if status != "pending"
                            else "var(--nm-text)"
                        )
                        title_deco = (
                            "line-through" if status != "pending" else "none"
                        )
                        ui.html(
                            f'<div style="font-weight:500;color:{title_color};'
                            f'text-decoration:{title_deco};">'
                            f'{_html_escape(title)}</div>'
                        )
                        meta_inner = (
                            f'<span class="nm-badge nm-badge--{prio_tone}">'
                            f'<span class="material-icons" '
                            f'style="font-size:10px;">local_fire_department</span> '
                            f'{priority}</span>'
                        )
                        if due_label:
                            meta_inner += (
                                f'<span class="nm-badge nm-badge--neutral">'
                                f'<span class="material-icons" '
                                f'style="font-size:10px;">schedule</span> '
                                f'{_html_escape(due_label)}</span>'
                            )
                        if src_text:
                            meta_inner += (
                                f'<span style="font-size:11px;'
                                f'color:var(--nm-text-3);">· {_html_escape(src_text)}</span>'
                            )
                        ui.html(
                            '<div style="display:flex;gap:8px;align-items:center;'
                            'flex-wrap:wrap;">'
                            f'{meta_inner}</div>'
                        )

                    # Per-row actions — pinned right via flex-shrink:0
                    with ui.row().classes("no-wrap items-center").style(
                        "gap:4px;flex-shrink:0;flex-grow:0;margin-left:auto;"
                    ):
                        if status != "done":
                            ui.button(icon="check",
                                      on_click=lambda _e=None, _id=tid: (
                                          _set_status(_id, "done"),
                                          ui.notify("Marked done",
                                                    position="bottom"),
                                          load_tasks(),
                                      )) \
                                .props("flat dense round size=sm "
                                       "color=stone-7") \
                                .tooltip("Mark done")
                        if status == "pending":
                            ui.button(icon="close",
                                      on_click=lambda _e=None, _id=tid: (
                                          _set_status(_id, "failed"),
                                          ui.notify("Skipped",
                                                    position="bottom"),
                                          load_tasks(),
                                      )) \
                                .props("flat dense round size=sm "
                                       "color=stone-7") \
                                .tooltip("Skip")
                        if status != "pending":
                            ui.button(icon="undo",
                                      on_click=lambda _e=None, _id=tid: (
                                          _set_status(_id, "pending"),
                                          ui.notify("Reopened",
                                                    position="bottom"),
                                          load_tasks(),
                                      )) \
                                .props("flat dense round size=sm "
                                       "color=stone-7") \
                                .tooltip("Reopen")
                        ui.button(icon="delete",
                                  on_click=lambda _e=None, _id=tid: (
                                      _delete(_id),
                                      ui.notify("Deleted",
                                                position="bottom"),
                                      load_tasks(),
                                  )) \
                            .props("flat dense round size=sm color=red-7") \
                            .tooltip("Delete")

    def _render_empty(filter_value: str):
        label = FILTER_LABELS.get(filter_value, filter_value).lower()
        if filter_value == "all":
            title = "No tasks yet"
        else:
            title = f"No {label} tasks"
        with task_list:
            ui.html(
                '<div class="nm-empty">'
                '<div class="nm-empty__icon">'
                '<span class="material-icons" style="font-size:44px;">'
                "checklist</span></div>"
                f'<div class="nm-empty__title">{_html_escape(title)}</div>'
                '<div class="nm-empty__hint">Tell Mnemo or type a quick task '
                "in the chat.</div>"
                '<div class="nm-empty__example">'
                '"Create a task: review PR, high priority"</div>'
                "</div>"
            )

    def load_tasks():
        tasks = _read_tasks()
        _render_stats(tasks)
        task_list.clear()
        cur_filter = filter_select.value or "all"
        if cur_filter != "all":
            tasks = [t for t in tasks if _status_of(t) == cur_filter]
        # Sort: pending first (by priority high→low, then due_date), then
        # done, then failed.
        pri_rank = {"high": 0, "medium": 1, "low": 2}
        stat_rank = {"pending": 0, "done": 1, "failed": 2}
        tasks.sort(key=lambda t: (
            stat_rank.get(_status_of(t), 0),
            pri_rank.get(t.get("priority", "medium"), 1),
            t.get("due_date") or "9999-99-99",
        ))
        if not tasks:
            _render_empty(cur_filter)
            return
        for t in tasks:
            _render_row(t)

    # ── New task dialog ──
    new_task_dialog = ui.dialog()
    with new_task_dialog:
        with ui.element("div").classes("nm-modal__card").style(
            "padding:24px;min-width:380px;"
        ):
            ui.html(
                '<h3 style="font-size:16px;margin-bottom:12px;'
                'color:var(--nm-text);font-weight:600;">New task</h3>'
            )
            nt_title = (
                ui.input(label="Title", placeholder="e.g. Review PR #482")
                .props("outlined dense")
                .classes("w-full")
            )
            nt_priority = (
                ui.select(
                    {"high": "High", "medium": "Medium", "low": "Low"},
                    value="medium",
                    label="Priority",
                )
                .props("outlined dense")
                .classes("w-full")
            )
            nt_due = (
                ui.input(label="Due (YYYY-MM-DD)", placeholder="optional")
                .props("outlined dense")
                .classes("w-full")
            )
            with ui.row().classes("w-full justify-end no-wrap").style(
                "gap:8px;margin-top:16px;"
            ):
                ui.button("Cancel",
                          on_click=lambda: new_task_dialog.close()) \
                    .props("flat color=stone-7")
                ui.button("Create", icon="add",
                          on_click=lambda: _create_task()) \
                    .props("color=orange-9")

    def _create_task():
        from datetime import datetime
        title = (nt_title.value or "").strip()
        if not title:
            ui.notify("Title required", type="warning", position="bottom")
            return
        tasks = _read_tasks()
        tasks.append({
            "id": str(uuid.uuid4()),
            "title": title,
            "priority": nt_priority.value or "medium",
            "status": "pending",
            "due_date": (nt_due.value or "").strip() or None,
            "category": "general",
            "created_at": datetime.now().isoformat(),
        })
        _write_tasks(tasks)
        nt_title.value = ""
        nt_due.value = ""
        nt_priority.value = "medium"
        new_task_dialog.close()
        ui.notify("Task created", position="bottom")
        load_tasks()

    new_task_btn.on("click", lambda: new_task_dialog.open())
    filter_select.on("update:model-value", lambda _e=None: load_tasks())

    load_tasks()
    # Auto-refresh every 15s — Mnemo creates tasks via tool calls and they
    # show up on next refresh. 3s was background churn for all 13 other tabs.
    ui.timer(15.0, load_tasks)


# ── Tab: Privacy ─────────────────────────────────────────────────────────────
