"""
Tab: study. Extracted from app.py.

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




def build_study_tab():
    """Port of design_handoff_noteminds_v1/prototype/tabs/study.jsx.

    Segmented control (Quiz / Flashcards / Plan / Gaps) + summary line
    + content panel. Preserves quiz_engine + spaced_repetition + study_plan
    + gap_detector backends."""
    import quiz_engine

    state = {"sub": "flashcards"}
    subs = [
        ("quiz", "Quiz", "science"),
        ("flashcards", "Flashcards", "layers"),
        ("plan", "Study plan", "calendar_today"),
        ("gaps", "Knowledge gaps", "warning"),
    ]

    # ── PageHead ──
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Study</div>'
                '<div class="nm-page-head__sub">Active recall, spaced '
                "repetition, gap detection — all driven by your notes.</div>"
            )

    # ── Segmented control ──
    seg_buttons: dict[str, object] = {}
    with ui.element("div").style(
        "display:flex;gap:4px;padding:4px;background:var(--nm-bg-elev);"
        "border:1px solid var(--nm-border);border-radius:12px;width:100%;"
    ) as seg_wrap:
        for sub_id, label, icon in subs:
            btn = ui.button().props("flat dense").style(
                "flex:1;padding:8px 12px;border:0;border-radius:8px;"
                "background:transparent;color:var(--nm-text-2);"
                "cursor:pointer;font-size:13px;font-weight:600;"
                "justify-content:center;"
            )
            with btn:
                ui.html(
                    '<div style="display:flex;align-items:center;gap:8px;'
                    'text-transform:none;font-family:inherit;">'
                    f'<span class="material-icons" style="font-size:14px;">'
                    f"{icon}</span> {_html_escape(label)}</div>"
                )
            btn.on("click", lambda _e=None, s=sub_id: _select_sub(s))
            seg_buttons[sub_id] = btn

    # ── Summary card ──
    summary_html = ui.html("")

    # ── Panel container — 4 hidden columns, one visible ──
    panels: dict[str, object] = {}
    for sub_id, *_ in subs:
        col = ui.column().classes("w-full").style("gap:14px;display:none;")
        panels[sub_id] = col
        with col:
            if sub_id == "quiz":
                _build_quiz_panel(quiz_engine)
            elif sub_id == "flashcards":
                _build_flashcards_panel()
            elif sub_id == "plan":
                _build_plan_panel()
            elif sub_id == "gaps":
                _build_gaps_panel()

    SUMMARIES = {
        "quiz": "Quiz from your notes",
        "flashcards": "{n} card{s} due today",
        "plan": "On track — keep going",
        "gaps": "Detect under-studied topics",
    }

    def _refresh_summary():
        sub = state["sub"]
        if sub == "flashcards":
            try:
                n = len(_shared._deck.due_today())
            except Exception:
                n = 0
            msg = SUMMARIES["flashcards"].format(
                n=n, s="" if n == 1 else "s",
            )
        else:
            msg = SUMMARIES.get(sub, "")
        summary_html.set_content(
            '<div class="nm-card" style="padding:14px 16px;">'
            '<div style="display:flex;align-items:center;gap:8px;">'
            '<span class="material-icons" '
            'style="font-size:14px;color:var(--nm-accent);">info</span>'
            f'<span style="font-size:13px;color:var(--nm-text-2);">'
            f'<strong style="color:var(--nm-text);">{_html_escape(msg)}.</strong>'
            "  Review now to stay on schedule.</span></div></div>"
        )

    def _select_sub(sub_id: str):
        state["sub"] = sub_id
        # Update button styles
        for sid, btn in seg_buttons.items():
            active = sid == sub_id
            bg = "var(--nm-accent-soft)" if active else "transparent"
            col = "var(--nm-accent)" if active else "var(--nm-text-2)"
            btn.style(
                f"flex:1;padding:8px 12px;border:0;border-radius:8px;"
                f"background:{bg};color:{col};"
                "cursor:pointer;font-size:13px;font-weight:600;"
                "justify-content:center;"
            )
        # Show/hide panels
        for sid, col in panels.items():
            if sid == sub_id:
                col.style("gap:14px;display:flex;flex-direction:column;")
            else:
                col.style("gap:14px;display:none;")
        _refresh_summary()

    # Initial selection
    _select_sub(state["sub"])
    # Re-fresh summary on a slow timer (catches deck changes from chat)
    ui.timer(5.0, _refresh_summary)


def _build_quiz_panel(quiz_engine):
    state = {"session": None}

    # ── Topic + count + difficulty + Start ──
    with ui.element("div").classes("nm-card").style("padding:16px;"):
        with ui.row().classes("w-full no-wrap items-end").style(
            "gap:8px;flex-wrap:wrap;"
        ):
            topic_in = (
                ui.input(placeholder="Topic, e.g. 'Spaced repetition'")
                .props("outlined dense")
                .classes("flex-1").style("min-width:200px;")
            )
            n_select = (
                ui.select({3: "3 questions", 5: "5 questions",
                           10: "10 questions"}, value=5)
                .props("outlined dense").style("width:160px;")
            )
            diff_select = (
                ui.select({"easy": "Easy", "medium": "Medium",
                           "hard": "Hard"}, value="medium")
                .props("outlined dense").style("width:120px;")
            )
            start_btn = ui.button("Start", icon="play_arrow") \
                .props("color=orange-9")

    quiz_area = ui.column().classes("w-full").style("gap:12px;")

    loading_label = ui.label("").style(
        "color:var(--nm-text-3);font-size:13px;font-style:italic;"
        "display:none;"
    )

    async def start_quiz():
        topic = (topic_in.value or "").strip()
        if not topic:
            ui.notify("Enter a topic first", type="warning",
                      position="bottom")
            return
        quiz_area.clear()
        loading_label.text = "Generating questions with Gemma 4…"
        loading_label.style("display:block;")

        res = await asyncio.to_thread(
            _shared._vector_store.search, topic, 8, "education"
        )
        docs = res.get("documents", [[]])[0]
        if not docs:
            res = await asyncio.to_thread(_shared._vector_store.search, topic, 5)
            docs = res.get("documents", [[]])[0]
        notes_text = "\n\n".join(docs) if docs else ""

        if not notes_text:
            loading_label.text = (
                f"No notes found on '{topic}'. Add some study notes first."
            )
            return

        session = await asyncio.to_thread(
            quiz_engine.create_session, notes_text, topic,
            int(n_select.value), str(diff_select.value), _shared.model_generate,
        )
        privacy_monitor.increment("local_inference_calls")
        state["session"] = session
        loading_label.style("display:none;")
        _render_question(quiz_area, session, quiz_engine)

    start_btn.on("click", start_quiz)


def _render_question(area, session, quiz_engine):
    area.clear()
    if session.is_done:
        with area:
            with ui.element("div").classes("nm-card").style("padding:24px;"):
                ui.html(
                    '<div style="font-size:18px;font-weight:600;'
                    'color:var(--nm-text);margin-bottom:8px;">'
                    "Quiz complete</div>"
                )
                summary = quiz_engine.format_summary(session)
                ui.markdown(summary).classes("w-full").style(
                    "color:var(--nm-text-2);font-size:13px;line-height:1.6;"
                )
        return

    q = session.current_question
    idx = session.current_index + 1
    total = len(session.questions)

    qstate = {"submitted": False, "busy": False}

    with area:
        with ui.element("div").classes("nm-card").style("padding:20px;"):
            # Header: badge + topic
            ui.html(
                '<div style="display:flex;align-items:center;gap:8px;'
                'margin-bottom:16px;">'
                f'<span class="nm-badge nm-badge--accent">'
                f"Question {idx} of {total}</span>"
                '<span style="flex:1;"></span>'
                '<span style="font-size:11px;color:var(--nm-text-3);">'
                f"Difficulty: {_html_escape(q.difficulty)}</span></div>"
            )
            # Question text
            ui.html(
                '<div style="font-size:18px;font-weight:600;line-height:1.4;'
                'margin-bottom:20px;color:var(--nm-text);">'
                f"{_html_escape(q.question)}</div>"
            )
            answer_in = (
                ui.textarea(placeholder="Type your answer…")
                .props("outlined autogrow")
                .classes("w-full")
            )
            grading_label = ui.label("").style(
                "color:var(--nm-text-3);font-size:12px;font-style:italic;"
                "margin-top:8px;"
            )
            score_label = ui.label("").classes("nm-hidden").style(
                "font-weight:600;margin-top:12px;"
            )
            result_md = ui.markdown("").classes("w-full").style(
                "color:var(--nm-text-2);font-size:13px;line-height:1.6;"
            )

            btn_row = ui.row().classes("w-full no-wrap").style(
                "gap:8px;margin-top:16px;justify-content:space-between;"
            )
            with btn_row:
                skip_btn = ui.button("Skip", icon="arrow_back") \
                    .props("flat color=stone-7")
                with ui.row().classes("no-wrap").style("gap:8px;"):
                    submit_btn = ui.button("Submit & next",
                                           icon="arrow_forward") \
                        .props("color=orange-9")
                    next_btn = ui.button("Next question",
                                         icon="arrow_forward") \
                        .props("color=orange-9").classes("nm-hidden")

            async def submit():
                if qstate["submitted"]:
                    return
                if qstate["busy"]:
                    return
                ans = (answer_in.value or "").strip()
                if not ans:
                    ui.notify("Write an answer first", type="warning")
                    return
                qstate["busy"] = True
                submit_btn.props("disable")
                grading_label.text = "Grading with Gemma 4…"
                try:
                    result = await asyncio.to_thread(
                        quiz_engine.evaluate_answer, q, ans, _shared.model_generate
                    )
                except Exception as e:
                    grading_label.text = f"Grading failed: {e}"
                    qstate["busy"] = False
                    submit_btn.props(remove="disable")
                    return
                privacy_monitor.increment("local_inference_calls")
                session.results.append(result)
                score = result.score
                color = ("var(--nm-success)" if score >= 7
                         else "#B45309" if score >= 4
                         else "#B91C1C")
                score_label.text = f"Score: {score}/10"
                score_label.classes(remove="nm-hidden")
                score_label.style(
                    f"font-weight:600;margin-top:12px;color:{color};"
                )
                result_md.content = quiz_engine.format_result(result)
                answer_in.props("readonly")
                submit_btn.classes(add="nm-hidden")
                skip_btn.classes(add="nm-hidden")
                next_btn.classes(remove="nm-hidden")
                grading_label.text = ""
                qstate["submitted"] = True
                qstate["busy"] = False

            async def next_q():
                session.current_index += 1
                _render_question(area, session, quiz_engine)

            submit_btn.on("click", submit)
            skip_btn.on("click", next_q)
            next_btn.on("click", next_q)


def _build_flashcards_panel():
    state = {"current_card": None}

    # Card area + stats grid
    card_area = ui.column().classes("w-full").style("gap:0;")
    stats_html = ui.html("")

    # SM-2 quality mapping (label → int 0-5 used by spaced_repetition.review)
    SM2_GRADES = [
        ("Again", "danger", 0),
        ("Hard", "warn", 2),
        ("Good", "accent", 4),
        ("Easy", "success", 5),
    ]

    def _refresh_stats():
        try:
            s = _shared._deck.stats()
        except Exception:
            s = {"due_today": 0, "total": 0, "mature": 0}
        # Retention = mature / total (rough proxy)
        ret = (s.get("mature", 0) / s["total"] * 100) if s.get("total") else 0
        stats_html.set_content(
            '<div class="nm-stats-grid">'
            + _graph_stat_tile_html(
                "Due today", str(s.get("due_today", 0)),
                "nothing pending" if not s.get("due_today") else "ready",
                "schedule")
            + _graph_stat_tile_html(
                "Total cards", str(s.get("total", 0)),
                f"{s.get('new', 0)} new", "layers")
            + _graph_stat_tile_html(
                "Mature retention", f"{int(ret)}%",
                "interval > 7 days", "trending_up", accent=True)
            + _graph_stat_tile_html(
                "Young cards", str(s.get("young", 0)),
                "interval ≤ 7 days", "schedule")
            + "</div>"
        )

    def _show_next():
        card_area.clear()
        try:
            due = _shared._deck.due_today()
        except Exception:
            due = []
        _refresh_stats()
        if not due:
            with card_area:
                ui.html(
                    '<div class="nm-empty">'
                    '<div class="nm-empty__icon">'
                    '<span class="material-icons" style="font-size:44px;">'
                    "check_circle</span></div>"
                    '<div class="nm-empty__title">No cards due today</div>'
                    '<div class="nm-empty__hint">Ask Mnemo to generate '
                    "flashcards from your study notes.</div>"
                    '<div class="nm-empty__example">'
                    '"Make 5 flashcards from my study notes on SM-2"</div>'
                    "</div>"
                )
            return

        card = due[0]
        state["current_card"] = card
        flipped = {"v": False}

        with card_area:
            with ui.element("div").classes("nm-card").style("padding:28px;"):
                # Header: badge + ease / interval / reps
                ui.html(
                    '<div style="display:flex;justify-content:space-between;'
                    'align-items:center;margin-bottom:16px;">'
                    '<span class="nm-badge nm-badge--accent">'
                    f"Card 1 of {len(due)} due</span>"
                    '<span style="font-size:11px;color:var(--nm-text-3);">'
                    f"Ease {card.ease_factor:.2f} · Interval {card.interval} d "
                    f"· Reps {card.repetitions}</span></div>"
                )
                # Flip surface — ui.button + nested ui.html (set_content updates)
                flip_btn = ui.button().props("flat dense").classes("w-full").style(
                    "min-height:200px;background:var(--nm-bg-soft);"
                    "border-radius:12px;padding:32px;cursor:pointer;"
                    "border:0;text-align:center;"
                )
                with flip_btn:
                    flip_html = ui.html(
                        '<div style="text-transform:none;font-family:inherit;'
                        'color:var(--nm-text);">'
                        '<div style="font-size:11px;color:var(--nm-text-3);'
                        "text-transform:uppercase;letter-spacing:0.08em;"
                        'font-weight:600;margin-bottom:8px;">Question</div>'
                        '<div style="font-size:20px;font-weight:600;">'
                        f"{_html_escape(card.front)}</div>"
                        '<div style="margin-top:14px;font-size:12px;'
                        'color:var(--nm-text-3);">Click to reveal</div>'
                        "</div>"
                    )

                # Grade buttons (hidden until flipped)
                grade_row = ui.row().classes("w-full no-wrap").style(
                    "gap:8px;margin-top:16px;display:none;"
                )
                with grade_row:
                    for label, tone, q in SM2_GRADES:
                        ui.button(label,
                                  on_click=lambda _e=None, qq=q, lbl=label:
                                      _grade(qq, lbl)) \
                            .props("flat dense").classes(f"flex-1").style(
                                "padding:10px 12px;"
                                "border:1px solid var(--nm-border-strong);"
                                "border-radius:10px;"
                                "background:var(--nm-bg-elev);"
                                "cursor:pointer;font-weight:600;"
                                "color:var(--nm-text-2);font-size:13px;"
                            )

                def _flip():
                    flipped["v"] = not flipped["v"]
                    if flipped["v"]:
                        flip_btn.style(
                            "min-height:200px;background:var(--nm-accent-soft);"
                            "border-radius:12px;padding:32px;cursor:pointer;"
                            "border:0;text-align:center;"
                        )
                        flip_html.set_content(
                            '<div style="text-transform:none;font-family:inherit;'
                            'color:var(--nm-text);">'
                            '<div style="font-size:11px;color:var(--nm-text-3);'
                            "text-transform:uppercase;letter-spacing:0.08em;"
                            'font-weight:600;margin-bottom:8px;">Answer</div>'
                            '<div style="font-size:18px;font-weight:500;'
                            "line-height:1.5;max-width:520px;margin:0 auto;\">"
                            f"{_html_escape(card.back)}</div>"
                            "</div>"
                        )
                        grade_row.style(
                            "gap:8px;margin-top:16px;display:flex;"
                            "flex-wrap:nowrap;"
                        )
                    else:
                        flip_btn.style(
                            "min-height:200px;background:var(--nm-bg-soft);"
                            "border-radius:12px;padding:32px;cursor:pointer;"
                            "border:0;text-align:center;"
                        )
                        flip_html.set_content(
                            '<div style="text-transform:none;font-family:inherit;'
                            'color:var(--nm-text);">'
                            '<div style="font-size:11px;color:var(--nm-text-3);'
                            "text-transform:uppercase;letter-spacing:0.08em;"
                            'font-weight:600;margin-bottom:8px;">Question</div>'
                            '<div style="font-size:20px;font-weight:600;">'
                            f"{_html_escape(card.front)}</div>"
                            '<div style="margin-top:14px;font-size:12px;'
                            'color:var(--nm-text-3);">Click to reveal</div>'
                            "</div>"
                        )
                        grade_row.style(
                            "gap:8px;margin-top:16px;display:none;"
                        )

                def _grade(quality: int, label: str):
                    try:
                        _shared._deck.review(card.id, quality)
                    except Exception as e:
                        ui.notify(f"Grade failed: {e}",
                                  type="negative", position="bottom")
                        return
                    ui.notify(f"Graded: {label}", position="bottom")
                    _show_next()

                flip_btn.on("click", _flip)

    _show_next()


def _build_plan_panel():
    with ui.element("div").classes("nm-card").style("padding:16px;"):
        with ui.row().classes("w-full no-wrap items-end").style(
            "gap:8px;flex-wrap:wrap;"
        ):
            days_in = (
                ui.number(label="Days", value=7, min=1, max=30)
                .props("outlined dense").style("width:120px;")
            )
            hours_in = (
                ui.number(label="Hours/day", value=2.0, min=0.5, max=12,
                          step=0.5)
                .props("outlined dense").style("width:140px;")
            )
            generate_btn = ui.button("Generate plan", icon="auto_awesome") \
                .props("color=orange-9")

    plan_status = ui.label("").style(
        "color:var(--nm-text-3);font-size:12px;font-style:italic;"
    )
    plan_card = ui.element("div").classes("nm-card nm-hidden").style(
        "padding:20px;"
    )
    with plan_card:
        plan_md = ui.markdown("").classes("w-full").style(
            "color:var(--nm-text-2);font-size:13px;line-height:1.6;"
        )

    async def go():
        plan_status.text = "Generating plan with Gemma 4…"
        plan_card.classes(add="nm-hidden")
        try:
            weak = await asyncio.to_thread(
                study_plan_mod.get_weak_topics, _shared._deck
            )
            sched_text = ""
            try:
                import schedule_manager
                sched_text = schedule_manager.format_upcoming_text(
                    days=int(days_in.value)
                )
            except Exception:
                pass
            plan = await asyncio.to_thread(
                study_plan_mod.generate_plan,
                weak, sched_text, int(days_in.value),
                float(hours_in.value), _shared.model_generate, _shared._vector_store,
            )
            privacy_monitor.increment("local_inference_calls")
        except Exception as e:
            plan_status.text = f"Generation failed: {e}"
            return
        plan_status.text = ""
        plan_md.content = plan
        plan_card.classes(remove="nm-hidden")

    generate_btn.on("click", lambda: asyncio.create_task(go()))


def _build_gaps_panel():
    with ui.row().classes("w-full no-wrap").style("gap:8px;"):
        detect_btn = ui.button("Detect gaps", icon="search") \
            .props("color=orange-9")
        ui.space()
    gaps_col = ui.column().classes("w-full").style("gap:10px;")

    def _quiz_me(topic: str):
        ui.notify(f"Quiz on '{topic}' coming soon — switch to Quiz tab",
                  position="bottom")

    def refresh():
        gaps_col.clear()
        try:
            gaps = gap_detector.detect_gaps(
                deck=_shared._deck, vector_store=_shared._vector_store,
                quiz_log=analytics.load_quiz_log()
                if hasattr(analytics, "load_quiz_log") else [],
            )
        except Exception as e:
            with gaps_col:
                ui.html(
                    f'<div style="color:#B91C1C;font-size:13px;">'
                    f"Error: {_html_escape(str(e))}</div>"
                )
            return
        if not gaps:
            with gaps_col:
                ui.html(
                    '<div class="nm-empty">'
                    '<div class="nm-empty__icon">'
                    '<span class="material-icons" style="font-size:44px;">'
                    "check_circle</span></div>"
                    '<div class="nm-empty__title">No gaps detected</div>'
                    '<div class="nm-empty__hint">Keep studying — Mnemo will '
                    "flag topics with low confidence here.</div></div>"
                )
            return
        for gap in gaps:
            urgency = gap.get("urgency", 0.5)
            confidence = (
                "low" if urgency > 0.7 else
                "medium" if urgency > 0.4 else "high"
            )
            conf_color = (
                "var(--nm-warn)" if confidence == "low"
                else "var(--nm-text-3)"
            )
            icon_color = (
                "var(--nm-warn)" if confidence == "low"
                else "var(--nm-text-3)"
            )
            topic = gap.get("topic", "")
            msg = gap.get("message", "")
            n_notes = int(gap.get("n_notes", 1))
            with gaps_col:
                with ui.element("div").classes("nm-card").style("padding:16px;"):
                    with ui.row().classes("w-full no-wrap items-start").style(
                        "gap:12px;"
                    ):
                        ui.html(
                            f'<span class="material-icons" '
                            f'style="font-size:20px;color:{icon_color};'
                            f'margin-top:2px;">warning</span>'
                        )
                        with ui.column().classes("flex-1").style("gap:4px;"):
                            ui.html(
                                '<div style="font-weight:600;">'
                                f"{_html_escape(topic)}</div>"
                                '<div style="font-size:12px;'
                                'color:var(--nm-text-3);margin-top:4px;">'
                                "Confidence: <strong style=\"color:"
                                f"{conf_color}\">{confidence}</strong>"
                                f"  ·  {n_notes} note"
                                f"{'' if n_notes == 1 else 's'} reference this"
                                + (f"  ·  {_html_escape(msg)}" if msg else "")
                                + "</div>"
                            )
                        ui.button("Quiz me", icon="science",
                                  on_click=lambda _e=None, t=topic:
                                      _quiz_me(t)) \
                            .props("flat dense color=orange-9")

    detect_btn.on("click", refresh)


# ── Onboarding modal (shown once per browser) ────────────────────────────────
