"""
Tab: onboarding. Extracted from app.py.

`maybe_show_onboarding(force=False)` is called once at app startup and again
from Settings → About when the user clicks "Re-show welcome tour".
"""
import json
from pathlib import Path

from nicegui import ui

import config
from ui_pkg import state as _shared
from ui_pkg.theme import BRAND_MARK_SVG
from ui_pkg.widgets import _html_escape, notify_error


def maybe_show_onboarding(force: bool = False):
    """3-step onboarding stepper. Persistence via localStorage key
    `noteminds_onboarded`. When `force=True`, opens regardless of the flag
    (used by the Settings → About "Re-show welcome tour" button)."""
    state = {"step": 0}
    STEPS = [
        ("Meet Mnemo",
         "Your notes. Your GPU. Zero cloud. Mnemo runs entirely on your "
         "machine — capture quickly, ask anything, study what you forget."),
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
            footer = ui.element("div").style(
                "padding:14px 24px;border-top:1px solid var(--nm-border);"
                "display:flex;align-items:center;justify-content:space-between;"
                "background:var(--nm-bg-soft);"
                "border-bottom-left-radius:18px;"
                "border-bottom-right-radius:18px;"
            )
            with footer:
                ui.button("Skip tour",
                          on_click=lambda: _close_and_save()) \
                    .props("flat color=stone-7")
                nav_row = ui.row().classes("no-wrap").style("gap:8px;")
                with nav_row:
                    back_btn = ui.button("Back", icon="arrow_back",
                                         on_click=lambda: _set_step(
                                             state["step"] - 1
                                         )) \
                        .props("flat color=stone-7")
                    next_btn = ui.button("Next", icon="arrow_forward",
                                         on_click=lambda: _next_or_finish()) \
                        .props("color=orange-9")
            # Final-step CTA row (hidden until the last slide).
            final_row = ui.row().classes("no-wrap").style(
                "gap:8px;padding:0 24px 18px;justify-content:flex-end;"
                "background:var(--nm-bg-soft);"
                "border-bottom-left-radius:18px;"
                "border-bottom-right-radius:18px;"
            )
            final_row.classes(add="nm-hidden")
            with final_row:
                ui.button("Try sample notes", icon="auto_awesome",
                          on_click=lambda: _cta_sample()) \
                    .props("flat color=orange-9")
                ui.button("Import my notes", icon="upload_file",
                          on_click=lambda: _cta_import()) \
                    .props("flat color=orange-9")
                ui.button("Start fresh", icon="check",
                          on_click=lambda: _close_and_save()) \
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
            '<div style="text-align:center;font-size:15px;font-weight:600;'
            'color:var(--nm-text);letter-spacing:-0.01em;">'
            "Your notes. Your GPU. Zero cloud.</div>"
            '<div style="text-align:center;font-size:13.5px;'
            'color:var(--nm-text-2);max-width:420px;line-height:1.6;">'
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
            'padding:14px 16px;display:flex;align-items:center;gap:14px;">'
            '<span class="material-icons" '
            'style="font-size:32px;color:var(--nm-success);">verified_user'
            "</span>"
            '<div style="flex:1;">'
            '<div style="font-size:11px;color:var(--nm-success);'
            "text-transform:uppercase;letter-spacing:0.08em;"
            'font-weight:700;">Verified · this session</div>'
            '<div style="font-weight:700;font-size:22px;color:var(--nm-text);'
            'letter-spacing:-0.02em;">Notes stay local</div></div>'
            '<svg width="80" height="28" viewBox="0 0 80 28" '
            'style="flex-shrink:0;">'
            '<path d="M 1 14 L 79 14" stroke="#15803D" stroke-width="1.6" '
            'fill="none" stroke-linecap="round"/></svg>'
            "</div>"
            '<div style="margin-top:14px;font-size:13px;'
            'color:var(--nm-text-2);line-height:1.6;">'
            "The Privacy tab keeps a live counter, a log of every "
            "outbound network call, and three verification methods you can "
            "run yourself.</div>"
            '<div style="margin-top:10px;font-size:12.5px;'
            'color:var(--nm-text-3);line-height:1.55;">'
            "<b>The only outbound traffic:</b> a license check when you "
            "activate, and once every 30 days to confirm the license is "
            "still valid. No telemetry. No analytics. Your notes, voice, "
            "and chat never leave the machine.</div>"
            '<blockquote style="margin:14px 0 0;padding:10px 14px;'
            "border-left:3px solid var(--nm-accent);"
            "background:var(--nm-bg-soft);border-radius:0 8px 8px 0;"
            "font-style:italic;color:var(--nm-text-2);font-size:12.5px;\">"
            "Your notes never leave this device."
            '<div style="font-style:normal;font-size:11px;'
            'color:var(--nm-text-3);margin-top:4px;">— NoteMinds design '
            "principle #1</div></blockquote></div>"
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
            'letter-spacing:-0.02em;color:var(--nm-text);">'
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
            # First slide: rename Next to "Get Started" so first-run users
            # notice the primary action instead of accidentally clicking
            # Skip tour. Same button, louder label.
            next_btn.set_text("Get Started")
        else:
            back_btn.classes(remove="nm-hidden")
            next_btn.set_text("Next")
        # Last slide: hide Next, show the 3-CTA row instead.
        is_last = step == len(STEPS) - 1
        if is_last:
            next_btn.classes(add="nm-hidden")
            final_row.classes(remove="nm-hidden")
        else:
            next_btn.classes(remove="nm-hidden")
            final_row.classes(add="nm-hidden")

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

    def _ensure_samples_loaded():
        """Sample notes are auto-loaded by init_backend on a fresh install,
        but the user may have cleared them. Re-load if the store is empty."""
        try:
            vs = _shared._vector_store
            if vs is None:
                return
            if vs.notes_col.count() > 0:
                return
            p = config.SAMPLE_NOTES_FILE
            if not Path(p).exists():
                return
            notes = json.loads(Path(p).read_text(encoding="utf-8"))
            vs.load_sample_notes(notes)
        except Exception as ex:
            # Sample loading failing is non-fatal (onboarding just won't
            # show demo notes) — keep this as a warning, not an error.
            import sys as _sys, traceback as _tb
            print("[noteminds] Couldn't load sample notes", file=_sys.stderr)
            _tb.print_exception(type(ex), ex, ex.__traceback__)
            ui.notify("Couldn't load sample notes — they'll skip for now.",
                      type="warning", position="bottom")

    def _activate(tab: str):
        cb = getattr(_shared, "_activate_tab", None)
        if callable(cb):
            cb(tab)

    def _cta_sample():
        _ensure_samples_loaded()
        _close_and_save()
        _activate("Mnemo")
        ui.notify("20 sample notes ready — ask Mnemo anything.",
                  position="bottom")

    def _cta_import():
        _close_and_save()
        _activate("Import")

    _render()

    # Open: always when forced (Re-show welcome tour), otherwise only on
    # first visit (no localStorage flag yet).
    if force:
        ui.run_javascript(
            f'localStorage.removeItem("noteminds_onboarded");'
            f'getElement({dialog.id}).$refs.qRef.show();'
        )
    else:
        ui.run_javascript(
            f'if (!localStorage.getItem("noteminds_onboarded")) {{'
            f'  getElement({dialog.id}).$refs.qRef.show();'
            f'}}'
        )
