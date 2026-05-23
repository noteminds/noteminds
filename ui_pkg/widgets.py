"""
Reusable UI helpers shared across tabs.

These live here (not in any one tab module) because almost every tab uses
them: the brand avatar, time formatters, HTML escape, category → CSS class
mapping, and the live VRAM chip in the header.
"""
import html as _h
import sys
import traceback
from datetime import datetime

from nicegui import ui

import model_manager


# ── Error toast helper ───────────────────────────────────────────────────────
# Shows a friendly, actionable message to the user while logging the raw
# exception (with traceback) to stderr so launcher logs / `python app.py`
# still surface the technical detail for debugging. Replaces the old pattern
# of ui.notify(f"X failed: {ex}") which exposed Python tracebacks to users.

def notify_error(user_msg: str, exc: BaseException | None = None,
                 *, position: str = "bottom", timeout: int = 6000) -> None:
    """Show a user-friendly error toast and log the underlying exception.

    - user_msg: clean, actionable copy. Tell the user what to do next.
    - exc: optional exception caught in the calling code. Logged with full
      traceback to stderr; never shown to the user.
    """
    if exc is not None:
        print(f"[noteminds] {user_msg}", file=sys.stderr)
        traceback.print_exception(type(exc), exc, exc.__traceback__)
    ui.notify(user_msg, type="negative", position=position, timeout=timeout)


# ── Header chip ──────────────────────────────────────────────────────────────

def status_chip():
    """Live OFFLINE / VRAM badge in the header. Adds a Demo-mode pill that
    deep-links to Settings → Account when no license is active."""
    from ui_pkg import state as _shared

    with ui.row().classes("items-center gap-3 text-sm"):
        # Demo badge — wrapped in a container that we re-render via the
        # license observer so it disappears the moment the user activates.
        demo_slot = ui.row().classes("items-center").style("gap:0;")

        def _go_settings():
            if _shared._activate_tab:
                _shared._activate_tab("Settings")

        def _render_demo_pill():
            demo_slot.clear()
            if _shared.is_demo():
                with demo_slot:
                    pill = ui.button(
                        "Demo mode · Activate",
                        icon="lock_open",
                        on_click=_go_settings,
                    ).props("dense unelevated color=amber-8 no-caps")
                    pill.style(
                        "font-size:11px;font-weight:600;"
                        "padding:2px 10px;border-radius:999px;"
                        "text-transform:none;"
                    )

        _shared.register_license_observer(_render_demo_pill)
        _render_demo_pill()

        ui.html('<span class="nm-offline-pill">OFFLINE</span>')
        vram = ui.label(model_manager.vram_info()).classes("text-stone-500")
        ui.timer(2.0, lambda: setattr(vram, "text", model_manager.vram_info()))


# ── Brand avatar (inner SVG only — wrapper paints the coral bg) ──────────────

def _avatar_inner_svg(px: int = 18) -> str:
    return (
        f'<svg viewBox="0 0 64 64" width="{px}" height="{px}" aria-hidden="true">'
        '<path d="M 12 50 L 12 22 Q 12 14 20 14 Q 26 14 30 22 L 32 26 L 34 22 '
        'Q 38 14 44 14 Q 52 14 52 22 L 52 50" fill="none" stroke="#FDFCF6" '
        'stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
        '</svg>'
    )


# ── Time / HTML formatters ───────────────────────────────────────────────────

def _now_hm() -> str:
    return datetime.now().strftime("%H:%M")


def _now_hm_long() -> str:
    return datetime.now().strftime("%b %d, %H:%M")


def _html_escape(s: str) -> str:
    return _h.escape(s or "")


# ── Category / priority class maps ───────────────────────────────────────────

# Map backend categories (config.NOTE_CATEGORIES, 14 of them) onto the
# prototype's six color slots (.nm-cat--idea/task/meeting/reference/study/personal)
_CAT_TO_NM = {
    "todo": "task", "urgent": "task", "shopping": "task", "reminder": "task",
    "watchlist": "idea", "idea": "idea",
    "meeting": "meeting", "event": "meeting",
    "education": "study",
    "contact": "personal", "health": "personal",
    "travel": "personal", "finance": "personal",
    "reference": "reference",
}
_PRIO_TO_NM = {"high": "danger", "medium": "warn", "low": "neutral"}


def _cat_class(cat: str) -> str:
    return _CAT_TO_NM.get(cat, "reference")


# ── Graph stat tile (used by Graph tab and Add Note summary) ─────────────────

def render_related_rows(node_id: str, graph: dict, on_click,
                        empty_message: str = "No links yet.",
                        limit: int = 6) -> int:
    """Render the top-N graph neighbours of `node_id` as clickable rows into
    the surrounding NiceGUI context. Returns the number of rows rendered.

    `graph` is the dict produced by graph.build_graph / loaded from graph.json.
    `on_click(other_id)` is invoked when the user clicks a neighbour row.
    Falls back to a single italic line if no neighbours are found."""
    edges = (graph or {}).get("edges") or []
    nodes_by_id = {n["id"]: n for n in (graph or {}).get("nodes") or []}

    neighbours = []
    for e in edges:
        src, tgt = e.get("source"), e.get("target")
        if src == node_id:
            other = tgt
        elif tgt == node_id:
            other = src
        else:
            continue
        node = nodes_by_id.get(other)
        if not node:
            continue
        neighbours.append({
            "id": other,
            "label": node.get("label") or other,
            "category": node.get("category", "reference"),
            "type": node.get("type", "note"),
            "weight": float(e.get("weight", 0.0)),
            "kind": e.get("kind", "related"),
        })
    neighbours.sort(key=lambda x: -x["weight"])
    neighbours = neighbours[:limit]

    if not neighbours:
        ui.html(
            '<div style="color:var(--nm-text-3);font-size:12px;'
            f'font-style:italic;">{_h.escape(empty_message)}</div>'
        )
        return 0

    for nb in neighbours:
        cat_slot = _cat_class(nb["category"])
        kind = nb["kind"]
        kind_hint = ""
        if kind == "duplicate":
            kind_hint = (
                '<span style="color:#B45309;font-size:10px;margin-left:6px;'
                'text-transform:uppercase;letter-spacing:0.06em;'
                'font-weight:600;">duplicate</span>'
            )
        elif kind == "goal":
            kind_hint = (
                '<span style="color:#B45309;font-size:10px;margin-left:6px;'
                'text-transform:uppercase;letter-spacing:0.06em;'
                'font-weight:600;">goal</span>'
            )
        row = ui.element("div").classes("nm-related-row").style(
            "padding:8px 10px;border:1px solid var(--nm-border);"
            "border-radius:8px;background:var(--nm-bg-elev);"
            "cursor:pointer;display:flex;align-items:center;gap:8px;"
            "transition:background 0.12s;"
        )
        with row:
            ui.html(
                f'<span class="nm-badge nm-cat--{cat_slot}" '
                f'style="font-size:9px;text-transform:uppercase;'
                f'letter-spacing:0.06em;flex:none;">'
                f'{_h.escape(nb["category"])}</span>'
                f'<span style="flex:1;min-width:0;font-size:13px;'
                f'color:var(--nm-text);font-weight:500;overflow:hidden;'
                f'text-overflow:ellipsis;white-space:nowrap;">'
                f'{_h.escape(nb["label"])}</span>'
                f'<span class="nm-mono" style="font-size:10px;'
                f'color:var(--nm-text-3);flex:none;">{nb["weight"]:.2f}</span>'
                f'{kind_hint}'
            )
        row.on("click", lambda _e=None, _id=nb["id"]: on_click(_id))
    return len(neighbours)


def demo_lock_card(action_label: str, hint: str) -> None:
    """Render the standard demo-mode lock card. Called by gated tabs in lieu
    of their mutation UI.

    `action_label` describes what is blocked ("Adding notes", "Importing").
    `hint` is the one-liner shown under the title.

    The button switches to Settings → Account so the user can paste a key.
    """
    from ui_pkg import state as _shared

    def _go_activate():
        if _shared._activate_tab:
            _shared._activate_tab("Settings")

    with ui.element("div").classes("nm-card").style(
        "padding:32px;text-align:center;max-width:520px;margin:32px auto;"
    ):
        ui.html(
            '<div style="display:inline-flex;align-items:center;justify-content:center;'
            'width:48px;height:48px;border-radius:50%;background:#FEF3C7;'
            'margin-bottom:14px;">'
            '<span class="material-icons" style="font-size:24px;color:#92400E;">lock</span>'
            '</div>'
            f'<div style="font-size:17px;font-weight:600;color:var(--nm-text);margin-bottom:6px;">'
            f'{_h.escape(action_label)} is locked in demo mode</div>'
            f'<div style="font-size:13px;color:var(--nm-text-3);line-height:1.55;margin-bottom:18px;">'
            f'{_h.escape(hint)}</div>'
        )
        ui.button("Activate license", icon="key", on_click=_go_activate) \
            .props("unelevated color=orange-9")
        ui.html(
            '<div style="margin-top:14px;font-size:12px;color:var(--nm-text-3);">'
            "$29 lifetime · 3 devices · 30-day refund"
            "</div>"
        )


def _graph_stat_tile_html(label: str, value: str, delta: str,
                          icon: str, accent: bool = False) -> str:
    """Return one .nm-stat tile (Graph tab uses 4 of these)."""
    value_style = (
        'color:var(--nm-accent);' if accent else 'color:var(--nm-text);'
    )
    return (
        '<div class="nm-stat">'
        '<div style="display:flex;align-items:center;justify-content:space-between;">'
        f'<div class="nm-stat__label">{_h.escape(label)}</div>'
        f'<span class="material-icons" '
        f'style="font-size:16px;color:var(--nm-text-3);">{icon}</span>'
        '</div>'
        f'<div class="nm-stat__value" style="{value_style}">{_h.escape(value)}</div>'
        f'<div class="nm-stat__delta">{_h.escape(delta)}</div>'
        '</div>'
    )
