"""
Tab: privacy. Extracted from app.py.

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



def build_privacy_tab():
    """Port of design_handoff_noteminds_v1/prototype/tabs/privacy.jsx.

    Hero "0 bytes" green card + 6-tile activity grid with sparklines +
    3-card "Verify it yourself" section with per-card step-by-step modal."""
    from datetime import datetime

    # Per-counter rolling history (last 12 snapshots) for sparklines
    SPARK_KEYS = [
        "local_inference_calls",
        "notes_processed",
        "embedding_queries",       # may not exist — defaults to 0
        "audio_transcribed_sec",
        "tts_calls",
        "graph_rebuilds",          # may not exist — defaults to 0
    ]
    history: dict[str, list[float]] = {k: [] for k in SPARK_KEYS}
    history_zero: list[float] = [0.0] * 12

    def _push(key: str, value: float):
        h = history[key]
        h.append(float(value))
        if len(h) > 12:
            h.pop(0)

    def _sparkline_svg(data: list[float], w: int = 70, h: int = 20,
                       color: str = "#C96442") -> str:
        if not data:
            return ""
        pts = list(data)
        # Pad to at least 2 points
        if len(pts) == 1:
            pts = [pts[0], pts[0]]
        n = len(pts)
        mn, mx = min(pts), max(pts)
        rng = max(mx - mn, 1e-6)
        coords = []
        for i, v in enumerate(pts):
            x = (i / (n - 1)) * (w - 2) + 1
            y = h - 1 - ((v - mn) / rng) * (h - 2)
            coords.append(f"{x:.1f},{y:.1f}")
        path = "M " + " L ".join(coords)
        # Flat-zero gets a horizontal baseline
        if mx == mn:
            y = h / 2
            path = f"M 1 {y:.1f} L {w - 1:.1f} {y:.1f}"
        return (
            f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'style="display:block;">'
            f'<path d="{path}" stroke="{color}" stroke-width="1.4" '
            f'fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
            f"</svg>"
        )

    # ── PageHead ──
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Privacy</div>'
                '<div class="nm-page-head__sub">Live counters of everything '
                "that happens on this machine — and a definitive count of "
                "what leaves it.</div>"
            )

    # ── Hero zero-bytes card ──
    hero_html = ui.html("")

    # ── Local activity section label + 6-tile grid ──
    ui.html(
        '<div style="font-size:11px;color:var(--nm-text-3);'
        "text-transform:uppercase;letter-spacing:0.08em;"
        'font-weight:600;margin-top:4px;">Local activity (last 24h)</div>'
    )
    counters_grid_html = ui.html("")

    # ── Network log — Tier-3 transparency ──
    ui.html(
        '<div style="font-size:11px;color:var(--nm-text-3);'
        "text-transform:uppercase;letter-spacing:0.08em;"
        'font-weight:600;margin-top:8px;">Outbound network calls</div>'
    )
    network_log_html = ui.html("")

    # ── Verify it yourself section ──
    ui.html(
        '<div style="font-size:11px;color:var(--nm-text-3);'
        "text-transform:uppercase;letter-spacing:0.08em;"
        'font-weight:600;margin-top:4px;">Verify it yourself</div>'
    )

    # 3 verify cards
    VERIFY = {
        "devtools": {
            "title": "Verify with Chrome DevTools",
            "blurb": (
                "Open Network tab. Reload. Click each request — every URL "
                "is localhost or /static."
            ),
            "icon": "manage_search",
            "steps": [
                "Open this page (http://localhost:7860).",
                "Right-click → Inspect → switch to the Network tab.",
                "Check 'Disable cache' and hit Reload.",
                "Click through every tab: Mnemo, Add Note, Search, Graph, "
                "Tasks, Schedule, Study, Photo, Import, Privacy, Settings.",
                "Sort by Domain. You should see only localhost:7860 (or "
                "/_nm/, /static/).",
                "If anything else appears — fonts.googleapis.com, unpkg, "
                "cdnjs — open an issue. That's a regression, not a feature.",
            ],
            "mono": False,
        },
        "netstat": {
            "title": "Verify with netstat / lsof",
            "blurb": (
                "Inspect active sockets at the OS level. Mnemo only binds "
                "7860 on localhost."
            ),
            "icon": "lan",
            "steps": [
                "macOS / Linux: lsof -p $(pgrep -f noteminds) | grep -i tcp",
                "Windows (PowerShell): Get-NetTCPConnection -OwningProcess "
                "(Get-Process noteminds).Id",
                "You'll see one listening socket on port 7860, bound to "
                "127.0.0.1 or 0.0.0.0 (LAN sync).",
                "Established connections: only loopback. No outbound to "
                "public IPs.",
            ],
            "mono": True,
        },
        "wireshark": {
            "title": "Verify with Wireshark",
            "blurb": (
                "Capture on your active interface. Filter by this PID. "
                "You'll see only loopback."
            ),
            "icon": "shield",
            "steps": [
                "Install Wireshark, start a capture on your active network "
                "interface (Wi-Fi or Ethernet).",
                "In Wireshark, set capture filter: not host 127.0.0.1",
                "Use NoteMinds normally: add a note, search, run a quiz, "
                "transcribe a voice command.",
                "Stop the capture. Filter by your process IP — there should "
                "be zero packets matching NoteMinds activity.",
                "Loopback traffic is invisible by design — that's the "
                "entire point.",
            ],
            "mono": False,
        },
    }

    # Modal for verify steps
    verify_dialog = ui.dialog()
    verify_dialog_body = None
    with verify_dialog:
        with ui.element("div").classes("nm-modal__card").style(
            "padding:0;min-width:520px;max-width:560px;"
        ):
            verify_dialog_body = ui.html("")
            with ui.row().classes("w-full no-wrap justify-end").style(
                "gap:8px;padding:16px 20px;"
                "border-top:1px solid var(--nm-border);"
            ):
                ui.button("Close",
                          on_click=lambda: verify_dialog.close()) \
                    .props("flat color=stone-7")
                ui.button("Got it", icon="check",
                          on_click=lambda: verify_dialog.close()) \
                    .props("color=orange-9")

    def _open_verify(vid: str):
        v = VERIFY[vid]
        steps_html = []
        for s in v["steps"]:
            if v.get("mono") and any(
                s.startswith(p) for p in (
                    "macOS", "Windows", "lsof", "Get-NetTCP",
                )
            ):
                steps_html.append(
                    '<li style="margin-bottom:6px;">'
                    '<code class="nm-mono" style="background:var(--nm-bg-soft);'
                    'padding:2px 8px;border-radius:4px;display:inline-block;">'
                    f"{_html_escape(s)}</code></li>"
                )
            else:
                steps_html.append(
                    f'<li style="margin-bottom:6px;">{_html_escape(s)}</li>'
                )
        verify_dialog_body.set_content(
            '<div style="padding:24px;">'
            '<h3 style="font-size:18px;font-weight:600;margin-bottom:16px;'
            f'color:var(--nm-text);">{_html_escape(v["title"])}</h3>'
            '<ol style="padding-left:22px;margin:0;color:var(--nm-text-2);'
            'font-size:13.5px;line-height:1.7;">'
            + "".join(steps_html)
            + "</ol></div>"
        )
        verify_dialog.open()

    with ui.element("div").style(
        "display:grid;grid-template-columns:repeat(3,1fr);gap:12px;width:100%;"
    ):
        for vid, v in VERIFY.items():
            with ui.element("div").classes("nm-card").style(
                "padding:16px;cursor:pointer;"
            ) as verify_card:
                ui.html(
                    '<div style="display:flex;gap:12px;align-items:flex-start;">'
                    '<div style="width:36px;height:36px;border-radius:8px;'
                    "background:var(--nm-accent-soft);display:grid;"
                    'place-items:center;flex-shrink:0;">'
                    '<span class="material-icons" '
                    'style="font-size:18px;color:var(--nm-accent);">'
                    f"{v['icon']}</span></div>"
                    '<div style="flex:1;">'
                    f'<div style="font-weight:600;margin-bottom:4px;">'
                    f"{_html_escape(v['title'].replace('Verify with ', ''))}</div>"
                    '<div style="font-size:12px;color:var(--nm-text-3);'
                    f'line-height:1.5;">{_html_escape(v["blurb"])}</div>'
                    '<div style="margin-top:8px;font-size:12px;'
                    "color:var(--nm-accent);font-weight:600;"
                    'display:flex;align-items:center;gap:4px;">'
                    "How to verify "
                    '<span class="material-icons" style="font-size:12px;">'
                    "arrow_forward</span></div>"
                    "</div></div>"
                )
                verify_card.on("click",
                               lambda _e=None, vv=vid: _open_verify(vv))

    # ── Render helpers ──
    def _hero_html(now_label: str) -> str:
        spark = _sparkline_svg(history_zero, w=140, h=40, color="#15803D")
        return (
            '<div class="nm-zero-card" style="padding:24px;'
            "background:linear-gradient(135deg,#ECFDF5 0%,#D1FAE5 100%);"
            "border:1px solid #A7F3D0;border-radius:16px;\">"
            '<div style="display:flex;align-items:center;gap:24px;'
            'flex-wrap:wrap;">'
            '<div style="width:64px;height:64px;border-radius:16px;'
            "background:white;display:grid;place-items:center;"
            "box-shadow:0 2px 8px rgba(21,128,61,0.15);flex-shrink:0;\">"
            '<span class="material-icons" '
            'style="font-size:36px;color:var(--nm-success);">'
            "verified_user</span></div>"
            '<div style="flex:1;min-width:220px;">'
            '<div style="font-size:11px;color:var(--nm-success);'
            "text-transform:uppercase;letter-spacing:0.08em;"
            f'font-weight:700;">Verified since boot · {_html_escape(now_label)}</div>'
            '<div style="font-size:38px;font-weight:700;color:var(--nm-text);'
            "letter-spacing:-0.03em;margin-top:4px;line-height:1;\">"
            "Your notes never leave this device "
            '<span style="font-size:18px;color:var(--nm-success);'
            'font-weight:600;">— see the log below for every outbound call</span></div>'
            '<div style="margin-top:6px;color:var(--nm-text-2);'
            'font-size:13px;">The only outbound traffic NoteMinds makes is '
            "license verification (once on activate, once every 30 days). "
            "Notes, voice, chat, and files — never.</div></div>"
            '<div style="flex-shrink:0;">'
            f"{spark}"
            '<div style="font-size:11px;color:var(--nm-success);'
            'text-align:center;margin-top:4px;font-weight:600;">'
            "notes stay local</div></div></div></div>"
        )

    def _tile_html(label: str, value: str, delta: str, icon: str,
                   spark_key: str) -> str:
        spark = _sparkline_svg(history.get(spark_key, []), w=70, h=20)
        return (
            '<div class="nm-stat">'
            '<div style="display:flex;align-items:center;'
            'justify-content:space-between;">'
            f'<div class="nm-stat__label">{_html_escape(label)}</div>'
            f'<span class="material-icons" '
            f'style="font-size:14px;color:var(--nm-text-3);">{icon}</span>'
            "</div>"
            f'<div class="nm-stat__value">{_html_escape(value)}</div>'
            '<div style="display:flex;justify-content:space-between;'
            'align-items:flex-end;margin-top:6px;">'
            f'<div class="nm-stat__delta" '
            f'style="color:var(--nm-success);">{_html_escape(delta)}</div>'
            f"{spark}"
            "</div></div>"
        )

    last_seen = {k: 0.0 for k in SPARK_KEYS}

    def render_stats():
        stats = privacy_monitor.get_stats()
        # Update history snapshots with deltas-friendly current totals
        now_vals = {
            "local_inference_calls": stats.get("local_inference_calls", 0),
            "notes_processed": stats.get("notes_processed", 0),
            "embedding_queries": stats.get("embedding_queries", 0),
            "audio_transcribed_sec": stats.get("audio_transcribed_sec", 0.0),
            "tts_calls": stats.get("tts_calls", 0),
            "graph_rebuilds": stats.get("graph_rebuilds", 0),
        }
        for k, v in now_vals.items():
            _push(k, v)
        # Compute simple deltas vs first sample in window
        def _delta(key: str) -> str:
            h = history[key]
            if len(h) < 2:
                return "since boot"
            d = h[-1] - h[0]
            return f"+{int(d) if isinstance(d, (int,)) or d == int(d) else round(d, 1)} since boot"

        # Update hero
        hero_html.set_content(_hero_html(
            datetime.now().strftime("%a %H:%M")
        ))

        # 6 tiles
        tiles_html = "".join([
            _tile_html(
                "Local inference calls",
                f"{now_vals['local_inference_calls']:,}",
                _delta("local_inference_calls"),
                "bolt", "local_inference_calls",
            ),
            _tile_html(
                "Notes processed",
                str(int(now_vals["notes_processed"])),
                _delta("notes_processed"),
                "post_add", "notes_processed",
            ),
            _tile_html(
                "Embedding queries",
                str(int(now_vals["embedding_queries"])),
                _delta("embedding_queries"),
                "search", "embedding_queries",
            ),
            _tile_html(
                "Whisper transcriptions",
                f"{int(now_vals['audio_transcribed_sec'])} s",
                _delta("audio_transcribed_sec"),
                "mic", "audio_transcribed_sec",
            ),
            _tile_html(
                "TTS syntheses",
                str(int(now_vals["tts_calls"])),
                _delta("tts_calls"),
                "graphic_eq", "tts_calls",
            ),
            _tile_html(
                "Graph rebuilds",
                str(int(now_vals["graph_rebuilds"])),
                _delta("graph_rebuilds"),
                "hub", "graph_rebuilds",
            ),
        ])
        counters_grid_html.set_content(
            '<div class="nm-stats-grid">' + tiles_html + "</div>"
        )

        network_log_html.set_content(_render_network_log())

    def _render_network_log() -> str:
        events = privacy_monitor.get_network_events()
        if not events:
            return (
                '<div class="nm-card" style="padding:16px 18px;">'
                '<div style="display:flex;align-items:center;gap:10px;">'
                '<span class="material-icons" style="color:var(--nm-success);'
                'font-size:18px;">verified</span>'
                '<div>'
                '<div style="font-size:13px;font-weight:600;color:var(--nm-text);">'
                "Zero outbound calls since install</div>"
                '<div style="font-size:12px;color:var(--nm-text-3);">'
                "Activate a license, or trigger Check now in Settings → Account, "
                "to see what a network call looks like."
                "</div></div></div></div>"
            )

        KIND_LABEL = {
            "license_activate": "Activate license",
            "license_revalidate": "Revalidate license",
        }
        STATUS_STYLE = {
            "ok": ("#D1FAE5", "var(--nm-success)"),
            "error": ("#FEE2E2", "#991B1B"),
            "offline": ("#FEF3C7", "#92400E"),
        }

        rows = []
        for ev in events[:20]:
            bg, fg = STATUS_STYLE.get(ev.get("status", ""), ("#F3F4F6", "var(--nm-text-3)"))
            kind = KIND_LABEL.get(ev.get("kind", ""), ev.get("kind", "—"))
            detail = ev.get("detail", "")
            detail_html = (
                f'<span style="color:var(--nm-text-3);font-size:12px;">'
                f' · {_html_escape(detail)}</span>' if detail else ''
            )
            rows.append(
                '<div style="display:grid;'
                'grid-template-columns:140px 1fr 80px;'
                'gap:12px;padding:10px 14px;'
                'border-bottom:1px solid var(--nm-border);align-items:center;">'
                f'<div style="font-family:ui-monospace,monospace;font-size:12px;'
                f'color:var(--nm-text-3);">{_html_escape(ev.get("ts", ""))}</div>'
                f'<div style="font-size:13px;color:var(--nm-text);">'
                f'<strong>{_html_escape(kind)}</strong> '
                f'<span style="color:var(--nm-text-3);font-family:ui-monospace,monospace;'
                f'font-size:12px;">{_html_escape(ev.get("endpoint", ""))}</span>'
                f'{detail_html}</div>'
                f'<div style="text-align:right;">'
                f'<span style="padding:2px 8px;border-radius:999px;'
                f'background:{bg};color:{fg};font-size:11px;font-weight:600;'
                f'text-transform:uppercase;">{_html_escape(ev.get("status", ""))}</span>'
                f'</div></div>'
            )

        return (
            '<div class="nm-card" style="padding:0;overflow:hidden;">'
            '<div style="padding:10px 14px;background:var(--nm-bg-soft);'
            'font-size:11px;color:var(--nm-text-3);'
            'text-transform:uppercase;letter-spacing:0.06em;font-weight:600;">'
            f'{len(events)} event{"" if len(events)==1 else "s"} total · '
            f'showing latest {min(20, len(events))}</div>'
            + "".join(rows) +
            '</div>'
        )

    render_stats()
    # 15s — privacy log entries appear on rare network calls (license
    # check every 30 days); refreshing every 3s was background churn.
    ui.timer(15.0, render_stats)


# ── Tab: Schedule ────────────────────────────────────────────────────────────
