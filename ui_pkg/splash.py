"""Splash screen shown while init_backend runs in the background.

Rendered from `main_page()` in app.py when `_init_state["done"]` is False.
A NiceGUI timer polls progress every ~300ms and either updates the bar /
label, or — when done — reloads the page so the main UI takes over. On
fatal init error the splash switches to an actionable failure state.
"""
from nicegui import ui

from ui_pkg import state as _state
from ui_pkg.theme import BRAND_MARK_SVG


def render_splash() -> None:
    """Build the splash UI. Safe to call from inside an @ui.page handler."""
    # Centered column. Using absolute positioning so the splash fills the
    # viewport regardless of NiceGUI's default layout offsets.
    with ui.column().classes("absolute-center items-center").style(
        "gap: 18px; text-align: center; max-width: 420px;"
    ):
        # Brand mark, sized up for the splash. The SVG already has the
        # rounded square background built in.
        logo_svg = BRAND_MARK_SVG.replace(
            'width="64" height="64"', 'width="96" height="96"',
        )
        ui.html(f'<div style="line-height:0;">{logo_svg}</div>')

        ui.label("NoteMinds").style(
            "font-size: 28px; font-weight: 600; "
            "color: var(--nm-text); margin-top: 4px;"
        )

        # Progress bar — orange to match the brand accent. `instant-feedback`
        # makes value changes animate smoothly without a queue lag.
        bar = (
            ui.linear_progress(value=0, show_value=False)
            .props("instant-feedback color=orange-9 rounded")
            .style("width: 280px; height: 6px; margin-top: 6px;")
        )

        status = ui.label("Starting…").style(
            "font-size: 13px; color: var(--nm-text-3); "
            "min-height: 1.4em; line-height: 1.4;"
        )

        # Tagline — same as the onboarding hero.
        ui.label("Your notes. Your GPU. Zero cloud.").style(
            "font-size: 11px; color: var(--nm-text-3); "
            "letter-spacing: 0.08em; text-transform: uppercase; "
            "margin-top: 18px;"
        )

        # Error slot — hidden until init_backend captures an exception.
        error_box = ui.column().style(
            "display: none; gap: 10px; margin-top: 20px; "
            "padding: 16px; background: #FEF2F2; border: 1px solid #FECACA; "
            "border-radius: 10px; max-width: 380px;"
        )

    def _tick() -> None:
        s = _state.get_init_state()

        if s.get("error"):
            # Surface the failure and stop polling.
            bar.set_visibility(False)
            status.set_visibility(False)
            error_box.style("display: flex;")
            error_box.clear()
            with error_box:
                ui.label("Couldn't start NoteMinds.").style(
                    "color: #B91C1C; font-weight: 600; font-size: 14px;"
                )
                # Show the error string but cap the length so a long
                # traceback-style message doesn't blow out the card.
                msg = s["error"]
                if len(msg) > 240:
                    msg = msg[:237] + "…"
                ui.label(msg).style(
                    "font-size: 12px; color: var(--nm-text-3); "
                    "line-height: 1.5; font-family: ui-monospace, monospace;"
                )
                ui.label(
                    "Restart NoteMinds. If this keeps happening, email "
                    "support@noteminds.app with the message above."
                ).style("font-size: 12px; color: var(--nm-text-2);")
                with ui.row().style("gap: 8px; margin-top: 4px;"):
                    ui.button(
                        "Reload", icon="refresh",
                        on_click=lambda: ui.navigate.reload(),
                    ).props("unelevated color=orange-9 dense")
            timer.cancel()
            return

        # Normal progress update.
        bar.value = s["progress"] / 100.0
        status.text = s["label"]

        if s["done"]:
            timer.cancel()
            # Reload the page — main_page() will see done=True and render
            # the full UI on the next request.
            ui.navigate.reload()

    timer = ui.timer(0.3, _tick)
