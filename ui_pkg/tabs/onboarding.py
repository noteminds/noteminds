"""
Tab: onboarding. Extracted from app.py.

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



def maybe_show_onboarding():
    """3-step onboarding stepper. Ported from
    design_handoff_noteminds_v1/prototype/onboarding.jsx.
    Persistence via localStorage key `noteminds_onboarded`."""
    state = {"step": 0}
    STEPS = [
        ("Meet Mnemo",
         "Your local AI assistant for notes, tasks, and study. "
         "Runs entirely on your GPU — your notes never leave the machine."),
        ("Three things to try",
         "Mnemo is built around three loops. Pick whichever fits the moment "
         "— they all reinforce each other."),
        ("Privacy verified",
         "Every operation runs locally. You can prove it yourself with "
         "DevTools, netstat, or Wireshark."),
    ]

    dialog = ui.dialog().props("persistent maximized=false")
    with dialog:
        with ui.element("div").classes("nm-modal__card").style(
            "padding:0;min-width:560px;max-width:620px;"
        ):
            stepper_html = ui.html("")
            with ui.element("div").style("padding:20px 24px 24px;"):
                title_html = ui.html("")
                body_html = ui.html("")
                content_html = ui.html("")
            with ui.element("div").style(
                "padding:14px 24px;border-top:1px solid var(--nm-border);"
                "display:flex;align-items:center;justify-content:space-between;"
                "background:var(--nm-bg-soft);"
                "border-bottom-left-radius:18px;"
                "border-bottom-right-radius:18px;"
            ):
                ui.button("Skip tour",
                          on_click=lambda: _close_and_save()) \
                    .props("flat color=stone-7")
                with ui.row().classes("no-wrap").style("gap:8px;"):
                    back_btn = ui.button("Back", icon="arrow_back",
                                         on_click=lambda: _set_step(
                                             state["step"] - 1
                                         )) \
                        .props("flat color=stone-7")
                    next_btn = ui.button("Next", icon="arrow_forward",
                                         on_click=lambda: _next_or_finish()) \
                        .props("color=orange-9")

    # ── Slide bodies ──
    def _slide_meet_html() -> str:
        mark = BRAND_MARK_SVG.replace(
            'width="64" height="64"', 'width="48" height="48"',
        )
        return (
            '<div style="padding:20px 0;display:flex;flex-direction:column;'
            'align-items:center;gap:18px;">'
            '<div style="position:relative;width:96px;height:96px;'
            'display:grid;place-items:center;">'
            '<div style="position:absolute;inset:0;border-radius:50%;'
            "background:var(--nm-accent-soft);"
            'animation:nm-ping 2.4s ease-out infinite;"></div>'
            '<div style="position:absolute;inset:16px;border-radius:50%;'
            "background:var(--nm-accent-border, rgba(201,100,66,0.4));"
            'animation:nm-ping 2.4s ease-out 0.4s infinite;"></div>'
            '<div style="position:relative;width:56px;height:56px;'
            "border-radius:14px;background:var(--nm-accent);"
            "display:grid;place-items:center;"
            'box-shadow:0 6px 20px rgba(201,100,66,0.3);">'
            f"{mark}</div></div>"
            '<div style="text-align:center;font-size:13.5px;'
            "color:var(--nm-text-2);max-width:420px;line-height:1.6;\">"
            "Mnemo turns raw thoughts into a searchable knowledge graph. "
            "Capture quickly, ask anything, study what you forget. Nothing "
            "ever leaves your machine.</div></div>"
        )

    def _slide_things_html() -> str:
        items = [
            ("chat", "Ask Mnemo",
             'Try "what\'s on my schedule?" or "summarise the Q3 roadmap".'),
            ("post_add", "Capture a note",
             "Paste any thought in Add Note. Mnemo categorises and tags it."),
            ("school", "Quiz yourself",
             "Study → pick a topic from your notes, get active recall + "
             "SM-2 spacing."),
        ]
        rows = "".join(
            '<div style="display:flex;gap:14px;padding:12px 14px;'
            "border:1px solid var(--nm-border);border-radius:12px;"
            'align-items:flex-start;background:var(--nm-bg-elev);">'
            '<div style="width:36px;height:36px;border-radius:8px;'
            "background:var(--nm-accent-soft);display:grid;"
            'place-items:center;flex-shrink:0;">'
            f'<span class="material-icons" '
            f'style="font-size:18px;color:var(--nm-accent);">{icon}</span>'
            "</div><div>"
            f'<div style="font-weight:600;color:var(--nm-text);">'
            f"{_html_escape(title)}</div>"
            f'<div style="font-size:12.5px;color:var(--nm-text-3);'
            f'margin-top:2px;line-height:1.5;">{_html_escape(body)}</div>'
            "</div></div>"
            for icon, title, body in items
        )
        return (
            '<div style="display:flex;flex-direction:column;gap:10px;">'
            f"{rows}</div>"
        )

    def _slide_privacy_html() -> str:
        return (
            '<div>'
            '<div style="background:linear-gradient(135deg,#ECFDF5 0%,'
            "#D1FAE5 100%);border:1px solid #A7F3D0;border-radius:12px;"
            "padding:14px 16px;display:flex;align-items:center;gap:14px;\">"
            '<span class="material-icons" '
            'style="font-size:32px;color:var(--nm-success);">verified_user'
            "</span>"
            '<div style="flex:1;">'
            '<div style="font-size:11px;color:var(--nm-success);'
            "text-transform:uppercase;letter-spacing:0.08em;"
            'font-weight:700;">Verified · since boot</div>'
            '<div style="font-weight:700;font-size:22px;color:var(--nm-text);'
            'letter-spacing:-0.02em;">0 bytes sent</div></div>'
            '<svg width="80" height="28" viewBox="0 0 80 28" '
            'style="flex-shrink:0;">'
            '<path d="M 1 14 L 79 14" stroke="#15803D" stroke-width="1.6" '
            'fill="none" stroke-linecap="round"/></svg>'
            "</div>"
            '<div style="margin-top:14px;font-size:13px;'
            'color:var(--nm-text-2);line-height:1.6;">'
            "The Privacy tab keeps a live counter and links to three "
            "verification methods. If you ever see a non-zero outbound, "
            "it's a regression — and Mnemo will tell you which call did "
            "it.</div>"
            '<div style="margin-top:12px;font-style:italic;'
            "color:var(--nm-text-3);font-size:12px;text-align:center;\">"
            '"No data ever leaves this device."</div></div>'
        )

    SLIDES = [_slide_meet_html, _slide_things_html, _slide_privacy_html]

    def _stepper_html(step: int) -> str:
        bits: list[str] = []
        for i, (label, _b) in enumerate(STEPS):
            short = label.split()[0]
            done = i < step
            active = i == step
            bg = ("var(--nm-accent)" if done or active
                  else "var(--nm-bg-soft)")
            color = ("white" if done or active else "var(--nm-text-3)")
            border = (
                "0" if (done or active)
                else "1px solid var(--nm-border-strong)"
            )
            inner = (
                '<span class="material-icons" style="font-size:12px;">check'
                "</span>"
                if done else str(i + 1)
            )
            text_color = (
                "var(--nm-text)" if active else "var(--nm-text-3)"
            )
            bits.append(
                '<div style="display:flex;align-items:center;gap:8px;">'
                '<div style="width:22px;height:22px;border-radius:999px;'
                f"background:{bg};color:{color};display:grid;"
                "place-items:center;font-size:11px;font-weight:700;"
                f'border:{border};">{inner}</div>'
                f'<span style="font-size:12px;font-weight:600;'
                f'color:{text_color};">{_html_escape(short)}</span></div>'
            )
            if i < len(STEPS) - 1:
                line_bg = (
                    "var(--nm-accent)" if i < step else "var(--nm-border)"
                )
                bits.append(
                    f'<div style="flex:1;height:2px;background:{line_bg};'
                    'border-radius:1px;"></div>'
                )
        return (
            '<div style="padding:18px 24px 0;display:flex;'
            'align-items:center;gap:10px;">'
            + "".join(bits)
            + "</div>"
        )

    def _render():
        step = state["step"]
        title, body = STEPS[step]
        stepper_html.set_content(_stepper_html(step))
        title_html.set_content(
            '<div style="font-size:20px;font-weight:600;'
            "letter-spacing:-0.02em;color:var(--nm-text);\">"
            f"{_html_escape(title)}</div>"
        )
        body_html.set_content(
            '<div style="color:var(--nm-text-3);font-size:13px;'
            f'margin-top:4px;">{_html_escape(body)}</div>'
        )
        content_html.set_content(
            f'<div style="margin-top:18px;">{SLIDES[step]()}</div>'
        )
        if step == 0:
            back_btn.classes(add="nm-hidden")
        else:
            back_btn.classes(remove="nm-hidden")
        if step == len(STEPS) - 1:
            next_btn.props(remove="icon=arrow_forward")
            next_btn.props("icon=check")
            next_btn.text = "Get started"
        else:
            next_btn.props(remove="icon=check")
            next_btn.props("icon=arrow_forward")
            next_btn.text = "Next"

    def _set_step(i: int):
        state["step"] = max(0, min(len(STEPS) - 1, i))
        _render()

    def _next_or_finish():
        if state["step"] == len(STEPS) - 1:
            _close_and_save()
            return
        _set_step(state["step"] + 1)

    def _close_and_save():
        dialog.close()
        ui.run_javascript(
            'localStorage.setItem("noteminds_onboarded", "1");'
        )

    _render()

    # Open only if not previously dismissed
    ui.run_javascript(
        f'if (!localStorage.getItem("noteminds_onboarded")) {{'
        f'  getElement({dialog.id}).$refs.qRef.show();'
        f'}}'
    )


# ── Main page ────────────────────────────────────────────────────────────────
