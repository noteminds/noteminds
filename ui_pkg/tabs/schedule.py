"""
Tab: schedule. Extracted from app.py.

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


def __getattr__(name):
    if name in ("_agent", "_vector_store", "_deck", "_GRAPH_REBUILD_HOOK"):
        return getattr(_shared, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")



def build_schedule_tab():
    """Port of design_handoff_noteminds_v1/prototype/tabs/schedule.jsx.

    Week-view strip + click-to-filter day list. Backed by schedule_manager:
    get_all_events / create_event, plus direct json delete (no API for that)."""
    import schedule_manager
    from datetime import datetime, timedelta, date

    state = {
        "week_start": None,    # Monday of the visible week (date)
        "selected": None,      # selected date in that week
    }

    def _monday(d: date) -> date:
        return d - timedelta(days=d.weekday())

    state["week_start"] = _monday(date.today())
    state["selected"] = date.today()

    # ── PageHead ──
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Schedule</div>'
                '<div class="nm-page-head__sub">Events extracted from notes '
                "plus direct entries. Tap a day to see what's on.</div>"
            )
        with ui.element("div").classes("nm-page-head__actions"):
            ui.button("Week", icon="calendar_view_week") \
                .props("flat color=orange-9")
            new_event_btn = ui.button("New event", icon="add") \
                .props("color=orange-9")

    # ── Week-strip card (header + 7-col grid) ──
    with ui.element("div").classes("nm-card").style("padding:0;overflow:hidden;"):
        # Header row: "Week of X — Y" + prev/today/next
        with ui.row().classes("w-full no-wrap items-center").style(
            "padding:12px 16px;border-bottom:1px solid var(--nm-border);"
            "justify-content:space-between;"
        ):
            week_header = ui.html("")
            with ui.row().classes("no-wrap").style("gap:4px;"):
                ui.button(icon="chevron_left",
                          on_click=lambda: _shift_week(-1)) \
                    .props("flat dense round size=sm color=stone-7") \
                    .tooltip("Previous week")
                ui.button("This week",
                          on_click=lambda: _go_today()) \
                    .props("flat dense color=stone-7")
                ui.button(icon="chevron_right",
                          on_click=lambda: _shift_week(1)) \
                    .props("flat dense round size=sm color=stone-7") \
                    .tooltip("Next week")
        # 7-col grid (rebuilt on render)
        day_strip = ui.element("div").style(
            "display:grid;grid-template-columns:repeat(7,1fr);gap:0;"
        )

    # ── Day label + events region ──
    day_label_html = ui.html("")
    events_col = ui.column().classes("w-full").style("gap:8px;")

    # ── Helpers ──
    def _events_for(d: date, all_events: list) -> list:
        target_iso = d.isoformat()
        return [e for e in all_events if (e.get("date") or "") == target_iso]

    def _shift_week(weeks: int):
        state["week_start"] = state["week_start"] + timedelta(weeks=weeks)
        # Keep selected within the new week if currently in old week
        offset = (state["selected"] - state["week_start"]).days
        if offset < 0 or offset > 6:
            state["selected"] = state["week_start"]
        render()

    def _go_today():
        state["week_start"] = _monday(date.today())
        state["selected"] = date.today()
        render()

    def _select_day(d: date):
        state["selected"] = d
        render()

    def _delete_event(event_id: str):
        p = Path(config.SCHEDULE_FILE)
        if not p.exists():
            return
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            new = [e for e in data if e.get("id") != event_id]
            p.write_text(
                json.dumps(new, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
        except Exception as e:
            notify_error("Couldn't delete that event.", e)
            return
        ui.notify("Event deleted", position="bottom")
        render()

    def render():
        try:
            all_events = schedule_manager.get_all_events()
        except Exception as e:
            week_header.set_content(
                f'<div style="color:#B91C1C;font-size:13px;">'
                f'Error loading schedule: {_html_escape(str(e))}</div>'
            )
            return

        ws = state["week_start"]
        we = ws + timedelta(days=6)
        # Header text
        if ws.year == we.year:
            range_label = f"{ws.strftime('%b %d')} — {we.strftime('%b %d, %Y')}"
        else:
            range_label = (
                f"{ws.strftime('%b %d, %Y')} — "
                f"{we.strftime('%b %d, %Y')}"
            )
        week_header.set_content(
            '<div>'
            '<div style="font-size:11px;color:var(--nm-text-3);'
            "text-transform:uppercase;letter-spacing:0.08em;"
            'font-weight:600;">Week of</div>'
            f'<div style="font-weight:600;font-size:15px;">{range_label}</div>'
            '</div>'
        )

        # Day strip
        day_strip.clear()
        today = date.today()
        for i in range(7):
            d = ws + timedelta(days=i)
            count = len(_events_for(d, all_events))
            is_today = (d == today)
            is_active = (d == state["selected"])
            bg = "var(--nm-accent-soft)" if is_active else "transparent"
            border_right = (
                "1px solid var(--nm-border)" if i < 6 else "none"
            )
            label_color = (
                "var(--nm-accent)" if is_active else "var(--nm-text-3)"
            )
            day_color = (
                "var(--nm-accent)" if is_active
                else "var(--nm-text)" if is_today
                else "var(--nm-text-2)"
            )
            dot_html = (
                '<span style="position:absolute;bottom:-4px;left:50%;'
                "transform:translateX(-50%);width:4px;height:4px;"
                'border-radius:50%;background:var(--nm-accent);"></span>'
                if (is_today and not is_active) else ""
            )
            count_text = (
                f"{count} event{'' if count == 1 else 's'}"
                if count > 0 else "—"
            )
            count_color = (
                "var(--nm-text-3)" if count > 0 else "var(--nm-text-3)"
            )
            count_opacity = "1" if count > 0 else "0.6"
            label_text = d.strftime("%a")  # Mon, Tue, ...
            with day_strip:
                day_btn = ui.button().props("flat dense").style(
                    f"padding:14px 8px;border:0;border-right:{border_right};"
                    f"background:{bg};cursor:pointer;border-radius:0;"
                    "width:100%;min-height:80px;"
                )
                with day_btn:
                    ui.html(
                        '<div style="text-align:center;text-transform:none;'
                        'font-family:inherit;">'
                        f'<div style="font-size:10px;color:{label_color};'
                        "font-weight:600;letter-spacing:0.06em;"
                        f'text-transform:uppercase;margin-bottom:4px;">'
                        f"{label_text}</div>"
                        '<div style="font-size:20px;font-weight:600;'
                        f"color:{day_color};letter-spacing:-0.02em;"
                        "position:relative;display:inline-flex;"
                        'justify-content:center;align-items:center;">'
                        f"{d.day}{dot_html}</div>"
                        '<div style="margin-top:6px;font-size:10px;'
                        f"color:{count_color};opacity:{count_opacity};\">"
                        f"{count_text}</div>"
                        "</div>"
                    )
                day_btn.on("click", lambda _e=None, dd=d: _select_day(dd))

        # Day label + events for selected
        sel = state["selected"]
        day_label_html.set_content(
            '<div style="font-size:11px;color:var(--nm-text-3);'
            "text-transform:uppercase;letter-spacing:0.08em;"
            'font-weight:600;margin-bottom:10px;">'
            f"{sel.strftime('%A, %b %d')}</div>"
        )
        events_col.clear()
        evs = _events_for(sel, all_events)
        if not evs:
            with events_col:
                ui.html(
                    '<div class="nm-empty">'
                    '<div class="nm-empty__icon">'
                    '<span class="material-icons" style="font-size:44px;">'
                    "calendar_today</span></div>"
                    '<div class="nm-empty__title">Nothing scheduled</div>'
                    '<div class="nm-empty__hint">Tell Mnemo when something\'s '
                    "coming up.</div>"
                    '<div class="nm-empty__example">'
                    '"Add event: lunch Friday 1 pm"</div>'
                    "</div>"
                )
            return

        # Sort by time ascending
        evs.sort(key=lambda e: e.get("time") or "")
        for ev in evs:
            ev_id = ev.get("id", "")
            title = ev.get("title", "Event")
            time_s = ev.get("time") or ""
            loc = ev.get("location") or ""
            desc = ev.get("description") or ""
            source = ev.get("source", "note")
            tag = "personal" if source == "personal" else "work"
            bar_color = "#A78BFA" if tag == "personal" else "var(--nm-accent)"
            with events_col:
                with ui.element("div").classes("nm-card").style("padding:0;"):
                    with ui.row().classes("w-full no-wrap items-center").style(
                        "gap:14px;padding:14px 16px;"
                    ):
                        ui.html(
                            '<div style="width:64px;flex-shrink:0;text-align:center;">'
                            '<div style="font-size:18px;font-weight:600;'
                            "color:var(--nm-accent);letter-spacing:-0.02em;\">"
                            f"{_html_escape(time_s or '—')}</div>"
                            '<div style="font-size:10px;color:var(--nm-text-3);">'
                            f"{_html_escape(loc) if loc else ''}</div>"
                            "</div>"
                            '<div style="width:2px;height:32px;border-radius:1px;'
                            f'background:{bar_color};"></div>'
                        )
                        with ui.column().classes("flex-1 min-w-0").style("gap:2px;"):
                            ui.html(
                                '<div style="font-weight:600;">'
                                f"{_html_escape(title)}</div>"
                                '<div style="font-size:12px;color:var(--nm-text-3);'
                                'margin-top:2px;display:flex;gap:6px;align-items:center;">'
                                f'<span class="nm-badge nm-badge--'
                                f'{"info" if tag == "personal" else "accent"}">'
                                f"{tag}</span>"
                                + (f'<span> · {_html_escape(desc)}</span>'
                                   if desc else "")
                                + "</div>"
                            )
                        ui.button(icon="edit",
                                  on_click=lambda _e=None, _ev=ev:
                                      _open_edit_dialog(_ev)) \
                            .props("flat dense round size=sm color=stone-7") \
                            .tooltip("Edit")
                        ui.button(icon="delete",
                                  on_click=lambda _e=None, _id=ev_id:
                                      _delete_event(_id)) \
                            .props("flat dense round size=sm color=red-7") \
                            .tooltip("Delete")

    # ── New event dialog ──
    new_event_dialog = ui.dialog()
    with new_event_dialog:
        with ui.element("div").classes("nm-modal__card").style(
            "padding:24px;min-width:380px;"
        ):
            ui.html(
                '<h3 style="font-size:16px;margin-bottom:12px;'
                'color:var(--nm-text);font-weight:600;">New event</h3>'
            )
            ne_title = (
                ui.input(label="Title", placeholder="e.g. Lunch with Sam")
                .props("outlined dense").classes("w-full")
            )
            with ui.row().classes("w-full no-wrap").style("gap:8px;"):
                ne_date = (
                    ui.input(label="Date (YYYY-MM-DD)",
                             value=date.today().isoformat())
                    .props("outlined dense").classes("flex-1")
                )
                ne_time = (
                    ui.input(label="Time (HH:MM)", value="13:00")
                    .props("outlined dense").style("width:140px;")
                )
            ne_loc = (
                ui.input(label="Location (optional)")
                .props("outlined dense").classes("w-full")
            )
            ne_desc = (
                ui.input(label="Notes (optional)")
                .props("outlined dense").classes("w-full")
            )
            with ui.row().classes("w-full justify-end no-wrap").style(
                "gap:8px;margin-top:16px;"
            ):
                ui.button("Cancel",
                          on_click=lambda: new_event_dialog.close()) \
                    .props("flat color=stone-7")
                ui.button("Create", icon="add",
                          on_click=lambda: _create_event()) \
                    .props("color=orange-9")

    def _create_event():
        title = (ne_title.value or "").strip()
        if not title:
            ui.notify("Title required", type="warning", position="bottom")
            return
        date_s = (ne_date.value or "").strip()
        time_s = (ne_time.value or "00:00").strip()
        try:
            dt = datetime.fromisoformat(f"{date_s}T{time_s}")
        except Exception:
            ui.notify(
                "Use YYYY-MM-DD + HH:MM", type="warning", position="bottom",
            )
            return
        schedule_manager.create_event(
            title=title,
            dt=dt,
            location=(ne_loc.value or "").strip(),
            description=(ne_desc.value or "").strip(),
            source="personal",
        )
        ne_title.value = ""
        ne_loc.value = ""
        ne_desc.value = ""
        new_event_dialog.close()
        ui.notify("Event created", position="bottom")
        # Snap selection to the new event's day
        state["week_start"] = _monday(dt.date())
        state["selected"] = dt.date()
        render()

    # ── Edit event dialog ──
    # Mirrors the new-event dialog but pre-fills from an existing event and
    # rewrites it in-place by id. schedule_manager has no update API, so we
    # follow the same direct-JSON pattern _delete_event uses.
    edit_state = {"id": None}
    edit_dialog = ui.dialog()
    with edit_dialog:
        with ui.element("div").classes("nm-modal__card").style(
            "padding:24px;min-width:380px;"
        ):
            ui.html(
                '<h3 style="font-size:16px;margin-bottom:12px;'
                'color:var(--nm-text);font-weight:600;">Edit event</h3>'
            )
            ee_title = (
                ui.input(label="Title")
                .props("outlined dense").classes("w-full")
            )
            with ui.row().classes("w-full no-wrap").style("gap:8px;"):
                ee_date = (
                    ui.input(label="Date (YYYY-MM-DD)")
                    .props("outlined dense").classes("flex-1")
                )
                ee_time = (
                    ui.input(label="Time (HH:MM)")
                    .props("outlined dense").style("width:140px;")
                )
            ee_loc = (
                ui.input(label="Location (optional)")
                .props("outlined dense").classes("w-full")
            )
            ee_desc = (
                ui.input(label="Notes (optional)")
                .props("outlined dense").classes("w-full")
            )
            with ui.row().classes("w-full justify-end no-wrap").style(
                "gap:8px;margin-top:16px;"
            ):
                ui.button("Cancel",
                          on_click=lambda: edit_dialog.close()) \
                    .props("flat color=stone-7")
                ui.button("Save", icon="save",
                          on_click=lambda: _save_edit()) \
                    .props("color=orange-9")

    def _open_edit_dialog(ev: dict):
        edit_state["id"] = ev.get("id")
        ee_title.value = ev.get("title", "")
        ee_date.value = ev.get("date", "") or date.today().isoformat()
        ee_time.value = ev.get("time", "") or "00:00"
        ee_loc.value = ev.get("location", "") or ""
        ee_desc.value = ev.get("description", "") or ""
        edit_dialog.open()

    def _save_edit():
        ev_id = edit_state["id"]
        if not ev_id:
            edit_dialog.close()
            return
        title = (ee_title.value or "").strip()
        if not title:
            ui.notify("Title required", type="warning", position="bottom")
            return
        date_s = (ee_date.value or "").strip()
        time_s = (ee_time.value or "00:00").strip()
        try:
            dt = datetime.fromisoformat(f"{date_s}T{time_s}")
        except Exception:
            ui.notify(
                "Use YYYY-MM-DD + HH:MM", type="warning", position="bottom",
            )
            return
        p = Path(config.SCHEDULE_FILE)
        try:
            data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
            updated = False
            for e in data:
                if e.get("id") == ev_id:
                    e["title"] = title
                    e["date"] = dt.date().isoformat()
                    e["time"] = dt.strftime("%H:%M")
                    e["location"] = (ee_loc.value or "").strip()
                    e["description"] = (ee_desc.value or "").strip()
                    updated = True
                    break
            if not updated:
                ui.notify("Event vanished — refreshing", position="bottom")
                edit_dialog.close()
                render()
                return
            p.write_text(
                json.dumps(data, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
        except Exception as e:
            notify_error("Couldn't save your changes.", e)
            return
        edit_dialog.close()
        ui.notify("Event updated", position="bottom")
        state["week_start"] = _monday(dt.date())
        state["selected"] = dt.date()
        render()

    new_event_btn.on("click", lambda: new_event_dialog.open())
    render()
    # Auto-refresh so Mnemo-created events appear without a manual click.
    # 15s — Mnemo-created events are rare; full re-render every 3s was
    # over-eager. User actions trigger render() directly.
    ui.timer(15.0, render)


# ── Tab: Photo Note (vision) ─────────────────────────────────────────────────
