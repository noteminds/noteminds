"""
Tab: graph_tab. Extracted from app.py.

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
import graph_search
from agent import MnemoAgent
from function_calling import make_registry
from repositories import GoalsRepository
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
from ui_pkg.tabs.cytoscape_js import build_render_js




# Category → hex color (matches our warm theme, but each category gets a hue)
_CATEGORY_COLOR = {
    "todo":       "#C96442",
    "urgent":     "#DC2626",
    "shopping":   "#D97706",
    "watchlist":  "#9333EA",
    "education":  "#2563EB",
    "meeting":    "#0891B2",
    "contact":    "#0D9488",
    "idea":       "#CA8A04",
    "health":     "#059669",
    "finance":    "#16A34A",
    "travel":     "#0EA5E9",
    "reminder":   "#7C3AED",
    "event":      "#DB2777",
    "reference":  "#6B7280",
}


def build_graph_tab():
    """Knowledge graph view: Cytoscape.js force-directed mindmap with
    click-to-edit, pathfinding between two notes, weekly digest, duplicate
    detection, and Obsidian-vault export."""

    # Prefer a bundled local Cytoscape (./static/cytoscape.min.js) so the
    # "zero bytes to internet" guarantee holds. Fall back to CDN if absent.
    cyto_local = config.STATIC_DIR / "cytoscape.min.js"
    if cyto_local.exists():
        # Mount once, idempotent
        if not getattr(ng_app, "_nm_static_mounted", False):
            ng_app.add_static_files("/static", str(cyto_local.parent))
            ng_app._nm_static_mounted = True
        ui.add_head_html('<script src="/static/cytoscape.min.js"></script>')
    else:
        # CDN fallback — surfaces a one-time warning so the user knows they
        # downloaded ~180 KB at first run. Subsequent loads are browser-cached.
        ui.add_head_html(
            '<script src="https://unpkg.com/cytoscape@3/dist/cytoscape.min.js"></script>'
        )

    state = {
        "graph": graph_mod.load_cache() or {},
        "selected_id": None,
        "path_src": None,
        "goals_repo": GoalsRepository(),
    }

    with ui.column().classes("w-full").style("gap:20px;"):
        # ── PageHead ──
        with ui.element("div").classes("nm-page-head"):
            with ui.element("div").classes("nm-page-head__text"):
                ui.html(
                    '<div class="nm-page-head__title">Knowledge graph</div>'
                    '<div class="nm-page-head__sub">Notes and extracted '
                    "concepts, laid out by force-directed graph. PageRank "
                    "surfaces hubs.</div>"
                )
            with ui.element("div").classes("nm-page-head__actions"):
                ui.button("Rebuild", icon="refresh",
                          on_click=lambda: rebuild_graph()) \
                    .props("color=orange-9")
                ui.button("Goal", icon="flag",
                          on_click=lambda: goal_dialog_open()) \
                    .props("color=orange-9")
                ui.button("Concepts", icon="bubble_chart",
                          on_click=lambda: extract_concepts()) \
                    .props("flat color=orange-9")
                ui.button("Digest", icon="menu_book",
                          on_click=lambda: weekly_digest()) \
                    .props("flat color=orange-9")
                ui.button("Voice", icon="mic",
                          on_click=lambda: voice_nav_dialog.open()) \
                    .props("flat color=orange-9")
                ui.button("Export", icon="download",
                          on_click=lambda: export_vault()) \
                    .props("flat color=orange-9")

        # Subtle stats / voice status line under PageHead
        stats_label = ui.label("").classes("nm-mono").style(
            "font-size:11px;color:var(--nm-text-3);"
        )
        voice_status = ui.label("").style(
            "font-size:11px;color:var(--nm-text-3);font-style:italic;"
        )

        # ── Filter bar (own card, above graph) ──
        with ui.element("div").classes("nm-card").style(
            "padding:10px 14px;display:flex;align-items:center;gap:10px;"
            "flex-wrap:wrap;"
        ):
            ui.html(
                '<span class="material-icons" style="font-size:18px;'
                'color:var(--nm-text-3);">search</span>'
            )
            search_input = ui.input(placeholder="Search nodes…") \
                .props("dense outlined clearable") \
                .style("font-size:13px;min-width:220px;flex:1;max-width:300px;")

            category_filter = ui.select(
                options={c: config.CATEGORY_LABELS.get(c, c)
                         for c in config.NOTE_CATEGORIES},
                multiple=True,
                label="Category",
            ).props("dense outlined use-chips options-dense") \
             .style("font-size:12px;min-width:150px;max-width:240px;")

            priority_filter = ui.select(
                options={"high": "High", "medium": "Medium", "low": "Low"},
                multiple=True,
                label="Priority",
            ).props("dense outlined use-chips options-dense") \
             .style("font-size:12px;min-width:130px;max-width:200px;")

            status_filter = ui.select(
                options={"active": "Active", "archived": "Archived",
                         "deleted": "Deleted"},
                multiple=True,
                label="Status",
            ).props("dense outlined use-chips options-dense") \
             .style("font-size:12px;min-width:130px;max-width:200px;")

            type_filter = ui.select(
                options={"note": "Notes", "concept": "Concepts",
                         "goal": "Goals"},
                multiple=True,
                label="Type",
            ).props("dense outlined use-chips options-dense") \
             .style("font-size:12px;min-width:120px;max-width:170px;")

            tags_filter = ui.select(
                options=[],
                multiple=True,
                label="Tags",
                with_input=True,
            ).props("dense outlined use-chips options-dense") \
             .style("font-size:12px;min-width:130px;max-width:220px;")

            match_count_label = ui.label("").style(
                "font-size:11px;color:var(--nm-text-3);margin-left:auto;"
                "font-family:var(--nm-font-mono,monospace);"
            )

            def _reset_filters():
                search_input.value = ""
                category_filter.value = []
                priority_filter.value = []
                status_filter.value = []
                type_filter.value = []
                tags_filter.value = []
                _apply_filter()

            ui.button("Clear", icon="filter_alt_off", on_click=_reset_filters) \
                .props("flat dense color=stone-7") \
                .style("font-size:11px;")

        def _refresh_tag_options():
            facets = graph_search.collect_facets(state.get("graph") or {})
            tag_opts = sorted(facets.get("tags", {}).keys())
            tags_filter.options = tag_opts
            if tags_filter.value:
                tags_filter.value = [
                    t for t in tags_filter.value if t in tag_opts
                ]
            tags_filter.update()

        def _apply_filter(_e=None):
            filt = graph_search.filter_from_mapping({
                "query": search_input.value or "",
                "categories": category_filter.value or [],
                "priorities": priority_filter.value or [],
                "statuses": status_filter.value or [],
                "types": type_filter.value or [],
                "tags": tags_filter.value or [],
            })
            g = state.get("graph") or {}
            matched = graph_search.apply_filter(g, filt)
            total = len(g.get("nodes") or [])

            if filt.is_empty():
                match_count_label.text = ""
                ui.run_javascript(
                    "if(window.__nmCy){"
                    "const cy=window.__nmCy;"
                    "cy.elements().show();"
                    "cy.nodes().removeClass('nm-dim nm-match');"
                    "cy.edges().removeClass('nm-dim');}"
                )
                return

            match_count_label.text = f"{len(matched)} / {total} match"
            ids_js = json.dumps(matched)
            ui.run_javascript(
                "if(window.__nmCy){"
                "const cy=window.__nmCy;"
                f"const ids=new Set({ids_js});"
                "const matches=cy.nodes().filter(n=>ids.has(n.id()));"
                "const neighbors=matches.neighborhood('node').difference(matches);"
                "const visibleNodes=matches.union(neighbors);"
                "const visibleEdges=matches.connectedEdges();"
                "cy.elements().hide();"
                "visibleNodes.show();"
                "visibleEdges.show();"
                "cy.nodes().removeClass('nm-dim nm-match');"
                "cy.edges().removeClass('nm-dim');"
                "neighbors.addClass('nm-dim');"
                "matches.addClass('nm-match');"
                "visibleEdges.forEach(e=>{"
                "  if(!(ids.has(e.source().id()) && ids.has(e.target().id())))"
                "    e.addClass('nm-dim');"
                "});"
                "if(matches.length>0){cy.animate({"
                "fit:{eles:visibleNodes,padding:80}},{duration:300});}"
                "}"
            )

        search_input.on_value_change(_apply_filter)
        category_filter.on_value_change(_apply_filter)
        priority_filter.on_value_change(_apply_filter)
        status_filter.on_value_change(_apply_filter)
        type_filter.on_value_change(_apply_filter)
        tags_filter.on_value_change(_apply_filter)

        # ── Graph + collapsible side drawer ──
        # The grid switches between 1-col (drawer hidden) and 2-col (drawer
        # visible). Keeping the drawer collapsed by default gives the canvas
        # the full width — clicking a node opens it.
        _GRID_CLOSED = ("display:grid;grid-template-columns:1fr;gap:16px;"
                        "align-items:stretch;width:100%;")
        _GRID_OPEN = ("display:grid;grid-template-columns:1fr 360px;gap:16px;"
                      "align-items:stretch;width:100%;")
        grid_container = ui.element("div").style(_GRID_CLOSED)
        with grid_container:
            # Left: graph canvas card with overlays
            with ui.element("div").classes("nm-card").style(
                "padding:0;overflow:hidden;position:relative;min-height:640px;"
            ):
                cy_container = ui.element("div")
                cy_container.props('id="nm-cy"').style(
                    "width:100%;height:100%;min-height:640px;"
                    "background-color:#FAF8F1;"
                )
                empty_state = ui.element("div").classes("nm-graph-empty").style(
                    "position:absolute;inset:0;"
                    "flex-direction:column;align-items:center;"
                    "justify-content:center;text-align:center;"
                    "pointer-events:none;gap:8px;color:var(--nm-text-3);"
                )
                with empty_state:
                    ui.html(
                        '<span class="material-icons" '
                        'style="font-size:64px;color:var(--nm-text-3);'
                        'opacity:0.5;">hub</span>'
                        '<div style="font-weight:600;color:var(--nm-text-2);">'
                        "No knowledge graph yet</div>"
                        '<div style="font-size:12px;max-width:320px;'
                        'color:var(--nm-text-3);">Add a few notes first, '
                        "then click Rebuild to see how they connect.</div>"
                    )
                    # Real button instead of plain-text "Add Note tab"
                    # reference — one click jumps users to where they can
                    # actually start. Wrapped in a div so pointer-events
                    # are re-enabled (parent has pointer-events:none for
                    # the canvas underneath).
                    def _go_add():
                        cb = getattr(_shared, "_activate_tab", None)
                        if callable(cb):
                            cb("Add Note")
                    with ui.element("div").style(
                        "pointer-events:auto;margin-top:6px;"
                    ):
                        ui.button("Add your first note",
                                  icon="note_add",
                                  on_click=_go_add) \
                            .props("color=orange-9 unelevated")

                # Legend overlay (bottom-left)
                ui.html(
                    '<div style="position:absolute;left:14px;bottom:14px;'
                    "background:rgba(255,255,255,0.88);backdrop-filter:blur(4px);"
                    "border:1px solid var(--nm-border);border-radius:10px;"
                    "padding:8px 12px;display:flex;gap:14px;font-size:11px;"
                    "color:var(--nm-text-2);box-shadow:var(--nm-shadow-sm);"
                    'pointer-events:none;z-index:3;">'
                    '<span style="display:flex;align-items:center;gap:5px;">'
                    '<svg width="10" height="10"><circle cx="5" cy="5" r="3" '
                    'fill="#8C8578"/></svg>note</span>'
                    '<span style="display:flex;align-items:center;gap:5px;">'
                    '<svg width="10" height="10"><circle cx="5" cy="5" r="2.5" '
                    'fill="#C96442"/></svg>concept</span>'
                    '<span style="display:flex;align-items:center;gap:5px;">'
                    '<svg width="14" height="10"><circle cx="7" cy="5" r="5" '
                    'fill="#8C8578"/></svg>hub</span>'
                    '<span style="display:flex;align-items:center;gap:5px;">'
                    '<svg width="12" height="10"><circle cx="6" cy="5" r="5" '
                    'fill="#F59E0B"/></svg>goal</span>'
                    '<span style="display:flex;align-items:center;gap:5px;">'
                    '<svg width="20" height="3"><line x1="0" y1="1.5" '
                    'x2="20" y2="1.5" stroke="#DC2626" '
                    'stroke-dasharray="4 3" stroke-width="1.4"/></svg>'
                    "duplicate</span>"
                    "</div>"
                )

                # Mini-toolbar bottom-right (zoom)
                with ui.element("div").style(
                    "position:absolute;right:14px;bottom:14px;"
                    "display:flex;gap:6px;z-index:3;"
                ):
                    ui.button(icon="add",
                              on_click=lambda: ui.run_javascript(
                                  "if(window.__nmCy){"
                                  "window.__nmCy.zoom(window.__nmCy.zoom()*1.2);}"
                              )) \
                        .props("flat dense round size=sm color=stone-7") \
                        .tooltip("Zoom in") \
                        .style("background:white;border:1px solid var(--nm-border);")
                    ui.button(icon="remove",
                              on_click=lambda: ui.run_javascript(
                                  "if(window.__nmCy){"
                                  "window.__nmCy.zoom(window.__nmCy.zoom()/1.2);}"
                              )) \
                        .props("flat dense round size=sm color=stone-7") \
                        .tooltip("Zoom out") \
                        .style("background:white;border:1px solid var(--nm-border);")
                    ui.button(icon="center_focus_strong",
                              on_click=lambda: ui.run_javascript(
                                  "if(window.__nmCy){window.__nmCy.fit(null,40);}"
                              )) \
                        .props("flat dense round size=sm color=stone-7") \
                        .tooltip("Fit to view") \
                        .style("background:white;border:1px solid var(--nm-border);")

            # Right: side panel — collapsed by default, slides in on node click.
            _PANEL_HIDDEN = ("padding:0;overflow:hidden;display:none;"
                             "flex-direction:column;")
            _PANEL_SHOWN = ("padding:0;overflow:hidden;display:flex;"
                            "flex-direction:column;")
            side_panel = ui.element("div").classes("nm-card").style(_PANEL_HIDDEN)
            with side_panel:
                # Header block: cat badge + copy/delete/close + title + meta
                with ui.element("div").style(
                    "padding:16px;border-bottom:1px solid var(--nm-border);"
                ):
                    with ui.row().classes("w-full no-wrap items-center").style(
                        "gap:8px;"
                    ):
                        cat_badge_html = ui.html(
                            '<span class="nm-badge nm-cat--reference" '
                            'style="font-size:10px;text-transform:uppercase;'
                            'letter-spacing:0.06em;">reference</span>'
                        )
                        ui.space()
                        ui.button(icon="content_copy",
                                  on_click=lambda: _copy_selected()) \
                            .props("flat dense round size=sm color=stone-7") \
                            .tooltip("Copy")
                        ui.button(icon="delete",
                                  on_click=lambda: delete_selected()) \
                            .props("flat dense round size=sm color=red-7") \
                            .tooltip("Delete")
                        ui.button(icon="close",
                                  on_click=lambda: _show_side_panel(False)) \
                            .props("flat dense round size=sm color=stone-7") \
                            .tooltip("Close")
                    title_display = ui.html(
                        '<div style="font-weight:600;font-size:16px;'
                        'margin-top:8px;color:var(--nm-text);">Select a node</div>'
                    )
                    meta_display = ui.html(
                        '<div style="display:flex;gap:10px;font-size:11px;'
                        'color:var(--nm-text-3);margin-top:4px;align-items:center;">'
                        "<span>Click a node in the graph to inspect it.</span>"
                        "</div>"
                    )

                # Snippet section
                with ui.element("div").style("padding:16px;"):
                    ui.html(
                        '<div style="font-size:10px;color:var(--nm-text-3);'
                        "text-transform:uppercase;letter-spacing:0.08em;"
                        'font-weight:600;margin-bottom:6px;">Snippet</div>'
                    )
                    snippet_display = ui.html(
                        '<div style="color:var(--nm-text-2);font-size:13px;'
                        'line-height:1.6;">Linked nodes appear in the side '
                        "panel after selection.</div>"
                    )
                    # Goal-specific actions (Edit links / Delete). Hidden
                    # whenever a non-goal node is selected.
                    goal_actions = ui.row().style(
                        "gap:6px;margin-top:12px;display:none;"
                    )
                    with goal_actions:
                        ui.button("Edit goal", icon="edit",
                                  on_click=lambda: goal_dialog_open(
                                      state["selected_id"])) \
                            .props("color=orange-9 dense")
                        ui.button("Delete goal", icon="delete",
                                  on_click=lambda: _delete_goal()) \
                            .props("flat color=red-7 dense")

                # Related-notes section. Populated from state["graph"]["edges"]
                # on every node click; clicking a row jumps to that node both
                # in the side panel and in the Cytoscape canvas.
                with ui.element("div").style(
                    "padding:12px 16px 16px;"
                    "border-top:1px solid var(--nm-border);"
                ):
                    ui.html(
                        '<div style="font-size:10px;color:var(--nm-text-3);'
                        "text-transform:uppercase;letter-spacing:0.08em;"
                        'font-weight:600;margin-bottom:8px;">Related notes</div>'
                    )
                    related_wrap = ui.column().classes("w-full").style("gap:6px;")
                    with related_wrap:
                        ui.html(
                            '<div style="color:var(--nm-text-3);font-size:12px;'
                            'font-style:italic;">Select a node to see its '
                            'neighbours in the graph.</div>'
                        )

                # Edit (collapsed)
                edit_state = {"open": False}
                with ui.element("div").style(
                    "border-top:1px solid var(--nm-border);"
                ):
                    edit_toggle = ui.button().props("flat dense").classes(
                        "w-full"
                    ).style(
                        "padding:12px 16px;background:transparent;border:0;"
                        "cursor:pointer;justify-content:flex-start;"
                        "border-radius:0;"
                    )
                    with edit_toggle:
                        edit_chevron_html = ui.html(
                            '<div style="display:flex;align-items:center;'
                            "gap:8px;width:100%;text-transform:none;"
                            'font-family:inherit;">'
                            '<span class="material-icons" '
                            'style="font-size:13px;color:var(--nm-text-3);">'
                            "edit</span>"
                            '<span style="font-weight:600;font-size:12px;'
                            "color:var(--nm-text-2);letter-spacing:0.04em;"
                            'text-transform:uppercase;">Edit</span>'
                            '<span style="flex:1;"></span>'
                            '<span class="material-icons" '
                            'style="font-size:14px;color:var(--nm-text-3);">'
                            "expand_more</span>"
                            "</div>"
                        )
                    edit_body = ui.column().classes("w-full").style(
                        "padding:0 16px 16px;gap:10px;display:none;"
                    )
                    with edit_body:
                        title_input = (
                            ui.input(label="Title")
                            .props("outlined dense")
                            .classes("w-full")
                        )
                        category_select = (
                            ui.select(
                                {c: config.CATEGORY_LABELS.get(c, c)
                                 for c in config.NOTE_CATEGORIES},
                                label="Category",
                            )
                            .props("outlined dense")
                            .classes("w-full")
                        )
                        priority_select = (
                            ui.select(
                                {"high": "High", "medium": "Medium",
                                 "low": "Low"},
                                label="Priority",
                            )
                            .props("outlined dense")
                            .classes("w-full")
                        )
                        content_area = (
                            ui.textarea(label="Content")
                            .props("outlined autogrow")
                            .classes("w-full")
                        )
                        ui.button("Save changes", icon="check",
                                  on_click=lambda: save_selected()) \
                            .props("color=orange-9").classes("w-full")

                    def _toggle_edit():
                        edit_state["open"] = not edit_state["open"]
                        if edit_state["open"]:
                            edit_body.style("display:flex;")
                            chev = "expand_less"
                        else:
                            edit_body.style("display:none;")
                            chev = "expand_more"
                        edit_chevron_html.set_content(
                            '<div style="display:flex;align-items:center;'
                            "gap:8px;width:100%;text-transform:none;"
                            'font-family:inherit;">'
                            '<span class="material-icons" '
                            'style="font-size:13px;color:var(--nm-text-3);">'
                            "edit</span>"
                            '<span style="font-weight:600;font-size:12px;'
                            "color:var(--nm-text-2);letter-spacing:0.04em;"
                            'text-transform:uppercase;">Edit</span>'
                            '<span style="flex:1;"></span>'
                            '<span class="material-icons" '
                            'style="font-size:14px;color:var(--nm-text-3);">'
                            f"{chev}</span>"
                            "</div>"
                        )
                    edit_toggle.on("click", _toggle_edit)

                # Pathfinding tools
                with ui.element("div").style(
                    "padding:12px 16px 16px;"
                    "border-top:1px solid var(--nm-border);"
                ):
                    ui.html(
                        '<div style="font-size:10px;color:var(--nm-text-3);'
                        "text-transform:uppercase;letter-spacing:0.08em;"
                        'font-weight:600;margin-bottom:6px;">Pathfinding</div>'
                    )
                    path_status = ui.label(
                        "Set start, then select another node and find path."
                    ).style(
                        "font-size:11px;color:var(--nm-text-3);"
                        "font-style:italic;"
                    )
                    with ui.row().classes("w-full no-wrap").style(
                        "gap:6px;margin-top:8px;"
                    ):
                        ui.button("Set start", icon="flag",
                                  on_click=lambda: set_path_src()) \
                            .props("flat dense color=orange-9")
                        ui.button("Find path", icon="route",
                                  on_click=lambda: find_path()) \
                            .props("flat dense color=orange-9")
                    dup_label = ui.label("").style(
                        "color:#B45309;font-size:11px;margin-top:8px;"
                    )

        # ── 4-tile stats grid ──
        with ui.element("div").classes("nm-stats-grid"):
            stat_notes_html = ui.html(_graph_stat_tile_html(
                "Notes", "0", "add a note to begin", "post_add"))
            stat_concepts_html = ui.html(_graph_stat_tile_html(
                "Concepts", "0", "click Concepts to extract", "bubble_chart",
                accent=True))
            stat_edges_html = ui.html(_graph_stat_tile_html(
                "Edges", "0", "density 0.00", "share"))
            stat_hubs_html = ui.html(_graph_stat_tile_html(
                "Hubs (PageRank top 10%)", "0", "no hubs yet", "star"))

        digest_card = ui.card().classes(
            "w-full bg-white rounded-xl border border-stone-200 hidden"
        )
        with digest_card:
            digest_md = ui.markdown("").classes(
                "text-stone-700 text-sm p-4 prose max-w-none"
            )

        # ── Helper closures using `state` ──

        def _render_graph(g: dict, path_ids: Optional[list] = None):
            """Push the latest graph JSON into Cytoscape via run_javascript."""
            stats = g.get("stats", {})
            # Toggle empty-state overlay based on node count
            if stats.get("n_nodes", 0) == 0:
                empty_state.classes(remove="nm-hidden")
            else:
                empty_state.classes(add="nm-hidden")
            n_nodes = stats.get("n_nodes", 0)
            n_edges = stats.get("n_edges", 0)
            n_clusters = stats.get("n_clusters", 0)
            stats_label.text = (
                f"{n_nodes} notes · {n_edges} links · "
                f"{n_clusters} clusters · "
                f"built in {stats.get('build_ms', 0)} ms"
            )
            dup_n = stats.get("n_duplicate_pairs", 0)
            dup_label.text = (
                f"{dup_n} near-duplicate pair(s) detected (sim ≥ 0.90)"
                if dup_n else ""
            )

            # Refresh 4-tile stats grid
            nodes_all = g.get("nodes", [])
            n_note = sum(1 for n in nodes_all if n.get("type") == "note")
            n_concept = sum(1 for n in nodes_all if n.get("type") == "concept")
            density = (n_edges / max(1, n_note * (n_note - 1) / 2)
                       if n_note > 1 else 0.0)
            note_cents = [(n.get("centrality", 0.0), n.get("label", ""))
                          for n in nodes_all if n.get("type") == "note"]
            note_cents.sort(reverse=True)
            hub_cutoff = max(0.7, (note_cents[max(1, len(note_cents) // 10) - 1][0]
                                   if note_cents else 1.0))
            hubs = [(c, lbl) for c, lbl in note_cents if c >= hub_cutoff]
            top_hub = hubs[0][1] if hubs else ""
            stat_notes_html.set_content(_graph_stat_tile_html(
                "Notes", str(n_note),
                "no notes yet" if n_note == 0 else f"{n_note} indexed",
                "post_add"))
            stat_concepts_html.set_content(_graph_stat_tile_html(
                "Concepts", str(n_concept),
                "click Concepts to extract" if n_concept == 0
                else f"{n_concept} extracted",
                "bubble_chart", accent=True))
            stat_edges_html.set_content(_graph_stat_tile_html(
                "Edges", str(n_edges),
                f"density {density:.2f}", "share"))
            stat_hubs_html.set_content(_graph_stat_tile_html(
                "Hubs (PageRank top 10%)", str(len(hubs)),
                f"top: {top_hub}" if top_hub else "no hubs yet",
                "star"))

            # Build Cytoscape elements
            cy_elements = []
            path_set = set(path_ids or [])
            # Top-10% centrality → "hub" class so they get a glow
            cents = [n.get("centrality", 0.0) for n in g.get("nodes", []) if n.get("type") == "note"]
            hub_threshold = (sorted(cents, reverse=True)[max(1, len(cents) // 10) - 1]
                             if cents else 1.0)
            for n in g.get("nodes", []):
                ntype = n.get("type", "note")
                if ntype == "goal":
                    cls_parts = ["goal"]
                elif ntype == "concept":
                    cls_parts = ["concept"]
                else:
                    cls_parts = ["note"]
                if n["id"] in path_set:
                    cls_parts.append("highlighted")
                if (ntype == "note"
                        and n.get("centrality", 0.0) >= max(0.7, hub_threshold)):
                    cls_parts.append("hub")
                cy_elements.append({
                    "data": {
                        "id": n["id"],
                        "label": n["label"],
                        "category": n.get("category", "reference"),
                        "snippet": n.get("snippet", ""),
                        "type": n.get("type", "note"),
                        "centrality": n.get("centrality", 0.0),
                    },
                    "classes": " ".join(cls_parts),
                })
            for e in g.get("edges", []):
                cy_elements.append({
                    "data": {
                        "id": f"{e['source']}-{e['target']}",
                        "source": e["source"],
                        "target": e["target"],
                        "weight": e.get("weight", 0.5),
                        "kind": e.get("kind", "related"),
                    },
                    "classes": e.get("kind", "related"),
                })

            # Render Cytoscape via JS bridge — template lives in cytoscape_js.py.
            ui.run_javascript(build_render_js(cy_elements, _CATEGORY_COLOR, path_ids))

            # Sync filter dropdowns (tags depend on current graph contents)
            try:
                _refresh_tag_options()
                _apply_filter()
            except Exception:
                pass

        # JS-to-Python bridge: Cytoscape's tap handler posts to /_nm/graph/click,
        # which mutates a module-level state. A small ui.timer polls that state
        # and hydrates the side panel when version changes.
        click_track = {"version_seen": _graph_click_state["version"]}

        def _poll_click():
            v = _graph_click_state["version"]
            if v != click_track["version_seen"]:
                click_track["version_seen"] = v
                last = _graph_click_state["last_id"]
                if last:
                    _on_node_click(last)

        # 0.5s, not 0.25s — _poll_click reads a module-level state set by
        # the Cytoscape JS callback. Faster polling doesn't make clicks
        # feel any snappier (250ms vs 500ms is below perception threshold
        # for non-interactive feedback) but doubles the timer load.
        ui.timer(0.5, _poll_click)

        def _show_side_panel(open_: bool):
            """Toggle the right drawer + reflow grid + resize Cytoscape."""
            if open_:
                grid_container.style(_GRID_OPEN)
                side_panel.style(_PANEL_SHOWN)
            else:
                grid_container.style(_GRID_CLOSED)
                side_panel.style(_PANEL_HIDDEN)
                state["selected_id"] = None
            # Let CSS settle, then tell Cytoscape its container changed size.
            ui.timer(0.06, lambda: ui.run_javascript(
                "if(window.__nmCy){window.__nmCy.resize();}"
            ), once=True)

        def _render_related(node_id: str):
            """Rebuild the related-notes list from the cached graph edges.
            Delegates to widgets.render_related_rows for the row rendering so
            the Archive dialog can reuse the exact same layout."""
            from ui_pkg.widgets import render_related_rows
            related_wrap.clear()
            with related_wrap:
                render_related_rows(
                    node_id,
                    state.get("graph") or {},
                    on_click=_navigate_to,
                    empty_message=("No links yet. Rebuild the graph or add "
                                   "more notes — neighbours will surface "
                                   "here."),
                )

        def _navigate_to(node_id: str):
            """Jump to a neighbour: hydrate the side panel + focus the node
            in Cytoscape so the user sees where the related note sits."""
            _on_node_click(node_id)
            ui.run_javascript(
                "if(window.__nmCy){"
                "const cy=window.__nmCy;"
                f"const target=cy.$('#'+CSS.escape({json.dumps(node_id)}));"
                "if(target.length){"
                "cy.nodes().unselect();target.select();"
                "cy.animate({center:{eles:target},zoom:Math.max(cy.zoom(),1)},"
                "{duration:280});}}"
            )

        def _on_node_click(node_id: str):
            state["selected_id"] = node_id
            _show_side_panel(True)
            # Goal nodes live in goals.json, not ChromaDB — hydrate separately
            # and show a goal-flavored panel (description + linked notes count
            # + "Edit goal" button that re-opens the dialog).
            if node_id.startswith("goal::"):
                goal = state["goals_repo"].get(node_id)
                if not goal:
                    return
                cat_badge_html.set_content(
                    '<span class="nm-badge" style="font-size:10px;'
                    'text-transform:uppercase;letter-spacing:0.06em;'
                    'background:#FEF3C7;color:#B45309;'
                    'border:1px solid #F59E0B;">goal</span>'
                )
                title_display.set_content(
                    f'<div style="font-weight:600;font-size:16px;'
                    f'margin-top:8px;color:var(--nm-text);">'
                    f'{_html_escape(goal.title)}</div>'
                )
                n_links = len(goal.linked_note_ids)
                date_short = ""
                try:
                    date_short = goal.created_at.strftime("%b %d")
                except Exception:
                    pass
                meta_display.set_content(
                    '<div style="display:flex;gap:10px;font-size:11px;'
                    'color:var(--nm-text-3);margin-top:4px;align-items:center;">'
                    + (f'<span><span class="material-icons" '
                       f'style="font-size:10px;vertical-align:-1px;">flag</span>'
                       f' {_html_escape(date_short)}</span><span>·</span>'
                       if date_short else "")
                    + f'<span>{n_links} linked note(s)</span>'
                    + '<span>·</span><span style="color:#B45309;">'
                    + _html_escape(goal.status) + '</span>'
                    + '</div>'
                )
                snippet_display.set_content(
                    '<div style="color:var(--nm-text-2);font-size:13px;'
                    'line-height:1.6;white-space:pre-wrap;">'
                    + (_html_escape(goal.description)
                       if goal.description
                       else '<em style="color:var(--nm-text-3);">'
                            'No description.</em>')
                    + '</div>'
                )
                # Show goal action row (Edit / Delete)
                goal_actions.style("display:flex;")
                # Reset edit-mode form so accidental save doesn't clobber notes
                title_input.value = goal.title
                category_select.value = "reference"
                priority_select.value = "high"
                content_area.value = goal.description
                _render_related(node_id)
                return
            # Non-goal selection — hide goal action row
            goal_actions.style("display:none;")
            # Hydrate side panel from ChromaDB
            try:
                got = _shared._vector_store.notes_col.get(
                    ids=[node_id], include=["documents", "metadatas"]
                )
                if not got.get("ids"):
                    return
                doc = got["documents"][0]
                meta = got["metadatas"][0] or {}
            except Exception:
                return
            cat_raw = meta.get("category", "reference")
            title = (
                meta.get("source_title")
                or meta.get("summary", "")[:80]
                or "(untitled)"
            )
            # Read-mode displays
            cat_badge_html.set_content(
                f'<span class="nm-badge nm-cat--{_cat_class(cat_raw)}" '
                f'style="font-size:10px;text-transform:uppercase;'
                f'letter-spacing:0.06em;">{_html_escape(cat_raw)}</span>'
            )
            title_display.set_content(
                f'<div style="font-weight:600;font-size:16px;'
                f'margin-top:8px;color:var(--nm-text);">'
                f'{_html_escape(title)}</div>'
            )
            words = len((doc or "").split())
            n_links = 0
            try:
                g_cur = state.get("graph") or {}
                for e in g_cur.get("edges", []):
                    if e.get("source") == node_id or e.get("target") == node_id:
                        n_links += 1
            except Exception:
                n_links = 0
            created = meta.get("created_at") or meta.get("date") or ""
            try:
                from datetime import datetime
                date_short = datetime.fromisoformat(created).strftime("%b %d") \
                    if created else ""
            except Exception:
                date_short = ""
            meta_display.set_content(
                '<div style="display:flex;gap:10px;font-size:11px;'
                'color:var(--nm-text-3);margin-top:4px;align-items:center;">'
                + (f'<span><span class="material-icons" '
                   f'style="font-size:10px;vertical-align:-1px;">schedule</span> '
                   f'{_html_escape(date_short)}</span><span>·</span>'
                   if date_short else "")
                + f'<span>{words} words</span><span>·</span>'
                + f'<span>{n_links} links</span>'
                + '</div>'
            )
            snippet_text = (doc or "")[:600]
            snippet_display.set_content(
                f'<div style="color:var(--nm-text-2);font-size:13px;'
                f'line-height:1.6;white-space:pre-wrap;">'
                f'{_html_escape(snippet_text)}'
                f'{"…" if len(doc or "") > 600 else ""}</div>'
            )
            # Edit-mode field values
            title_input.value = title
            category_select.value = cat_raw
            priority_select.value = meta.get("priority", "medium")
            content_area.value = doc
            _render_related(node_id)

        def _copy_selected():
            nid = state["selected_id"]
            if not nid:
                ui.notify("Click a node first", position="bottom")
                return
            try:
                got = _shared._vector_store.notes_col.get(
                    ids=[nid], include=["documents"]
                )
                doc = (got.get("documents") or [""])[0]
            except Exception:
                doc = ""
            text_js = json.dumps(doc or "")
            ui.run_javascript(
                f"navigator.clipboard && navigator.clipboard.writeText({text_js});"
            )
            ui.notify("Copied", position="bottom")

        def _delete_goal():
            nid = state["selected_id"]
            if not nid or not nid.startswith("goal::"):
                return
            try:
                state["goals_repo"].delete(nid)
                state["selected_id"] = None
                _show_side_panel(False)
                goal_actions.style("display:none;")
                ui.notify("Goal deleted", type="positive", position="bottom")
                rebuild_graph()
            except Exception as e:
                notify_error("Couldn't delete that goal.", e, position="center")

        def save_selected():
            nid = state["selected_id"]
            if not nid:
                ui.notify("Click a node first", type="warning", position="bottom")
                return
            # Goals are managed via their own dialog, never via the
            # notes Edit accordion. Silently route accidental saves to the
            # goal updater so we never touch notes_col with a goal id.
            if nid.startswith("goal::"):
                try:
                    state["goals_repo"].update(
                        nid,
                        title=title_input.value or "",
                        description=content_area.value or "",
                    )
                    ui.notify("Goal saved", type="positive", position="bottom")
                    rebuild_graph()
                except Exception as e:
                    notify_error("Couldn't save that goal.", e, position="center")
                return
            new_meta = {
                "source_title": title_input.value or "",
                "category": category_select.value or "reference",
                "priority": priority_select.value or "medium",
                "summary": (content_area.value or "")[:200],
            }
            try:
                _shared._vector_store.update_note(
                    nid, text=content_area.value or None,
                    metadata_patch=new_meta,
                )
                ui.notify("Note saved. Rebuilding graph…", type="positive", position="bottom")
                rebuild_graph()
            except KeyError:
                ui.notify("Note not found in store", type="negative", position="bottom")
            except Exception as e:
                notify_error("Couldn't save that note.", e, position="center")

        def delete_selected():
            nid = state["selected_id"]
            if not nid:
                return
            # Route goal deletions to the goals repo — vector_store has no
            # record of them and would raise.
            if nid.startswith("goal::"):
                _delete_goal()
                return
            try:
                _shared._vector_store.delete_note(nid)
                state["selected_id"] = None
                title_input.value = ""
                content_area.value = ""
                _show_side_panel(False)
                ui.notify("Note deleted", type="positive", position="bottom")
                rebuild_graph()
            except Exception as e:
                notify_error("Couldn't delete that note.", e, position="center")

        def set_path_src():
            if not state["selected_id"]:
                ui.notify("Select a node first", type="warning", position="bottom")
                return
            state["path_src"] = state["selected_id"]
            path_status.text = (
                f"Start: {state['path_src'][:8]}… "
                "Now select another node and click 'Find path'."
            )

        def find_path():
            src = state["path_src"]
            dst = state["selected_id"]
            if not src or not dst or src == dst:
                ui.notify("Need two different nodes", type="warning", position="bottom")
                return
            path = graph_mod.shortest_path(state["graph"], src, dst)
            if not path:
                ui.notify("No path between these nodes", type="warning", position="bottom")
                path_status.text = "No path found."
                return
            path_status.text = (
                f"Path of {len(path)} nodes (highlighted)"
            )
            _render_graph(state["graph"], path_ids=path)

        def rebuild_graph():
            # Show progress in the stats label instead of a notify spam — one
            # rebuild click should not pile up four "Rebuilding…" toasts.
            stats_label.text = "Rebuilding graph…"
            try:
                g = graph_mod.build_graph(_shared._vector_store)
                graph_mod.save_cache(g)
                state["graph"] = g
                _render_graph(g)
            except Exception as e:
                stats_label.text = f"Rebuild failed: {e}"

        def rerender_graph():
            """Re-read graph.json from disk and redraw Cytoscape — no edge
            recomputation. Falls back to a full rebuild when the cache is
            missing so first-add-on-fresh-install still works."""
            try:
                g = graph_mod.load_cache()
                if g is None:
                    rebuild_graph()
                    return
                state["graph"] = g
                _render_graph(g)
            except Exception as e:
                stats_label.text = f"Refresh failed: {e}"

        # Expose rebuild_graph globally so Add Note / Import / Delete can
        # trigger it after they mutate the vector store. Without this, the
        # graph stays stale until the user manually clicks Rebuild.
        # Write to ui_pkg.state so other tabs (in their own modules) see it
        # via state._GRAPH_REBUILD_HOOK — a bare `global` here would only
        # bind in this module.
        _shared._GRAPH_REBUILD_HOOK = rebuild_graph
        _shared._GRAPH_RERENDER_HOOK = rerender_graph

        # ── Weekly digest (Phase 5) ──
        digest_state = {"busy": False}

        async def weekly_digest():
            if digest_state["busy"]:
                ui.notify("Digest already generating", type="warning", position="bottom")
                return
            digest_state["busy"] = True
            stats_label.text = "Generating weekly digest…"
            from datetime import datetime, timedelta
            cutoff = (datetime.now() - timedelta(days=7)).isoformat()
            data = _shared._vector_store.notes_col.get(
                include=["documents", "metadatas"]
            )
            recent_chunks = []
            for nid, doc, meta in zip(
                data.get("ids", []),
                data.get("documents", []),
                data.get("metadatas", []),
            ):
                meta = meta or {}
                # ChromaDB has no native time filter — best-effort from metadata
                created = meta.get("created_at") or meta.get("date") or ""
                if created and created < cutoff:
                    continue
                recent_chunks.append(
                    f"[{meta.get('category', '?')}] "
                    f"{meta.get('source_title', '') or meta.get('summary', '')}\n"
                    f"{doc[:300]}"
                )
            if not recent_chunks:
                # Fallback: take the most recent 20 by insertion order
                recent_chunks = [
                    f"[{(m or {}).get('category', '?')}] {(d or '')[:300]}"
                    for d, m in zip(
                        data.get("documents", [])[-20:],
                        data.get("metadatas", [])[-20:],
                    )
                ]
            corpus = "\n\n---\n\n".join(recent_chunks[:30])
            prompt = (
                "Below are notes from the last week. Write a single-paragraph, "
                "professional weekly recap a senior assistant would brief their "
                "executive on Monday morning. Identify the top three themes, "
                "any unresolved items, and one suggested focus for the coming "
                "week. No emojis. No headers. Plain prose, 5-8 sentences.\n\n"
                f"NOTES:\n{corpus}\n\nRECAP:"
            )
            digest_card.classes(remove="hidden")
            digest_md.content = "_Thinking…_"
            try:
                text = await asyncio.to_thread(
                    model_manager.generate,
                    [{"role": "user", "content": prompt}],
                    None, None, 500, 0.5,
                )
                privacy_monitor.increment("local_inference_calls")
                clean = model_manager.strip_tool_tokens(text)
                digest_md.content = "**Weekly recap**\n\n" + clean
                stats_label.text = ""
                ui.notify("Digest ready", type="positive", position="bottom")
            except Exception as e:
                digest_md.content = ("**Couldn't generate the digest.** "
                                     "The model may be busy — try again "
                                     "in a moment.")
                stats_label.text = ""
                notify_error("Couldn't generate the weekly digest.", e,
                             position="center")
            finally:
                digest_state["busy"] = False

        # ── Concept extraction (Phase 4) ──
        async def extract_concepts():
            """Ask Gemma to surface top-N concepts across all notes,
            then add them to the graph as diamond nodes linked to source notes."""
            data = _shared._vector_store.notes_col.get(include=["documents", "metadatas"])
            if not data.get("ids"):
                ui.notify("Add some notes first", type="warning", position="bottom")
                return
            # Sample up to 20 notes for the prompt (kept smaller than before so
            # E2B's 8K context doesn't spill — the prompt was hanging on long
            # corpora because the model couldn't fit "extract N concepts" in
            # the remaining token budget).
            sample = []
            for nid, doc in list(zip(data["ids"], data["documents"]))[:20]:
                sample.append(f"[{nid}]\n{(doc or '')[:200]}")
            # Explicit two-shot example dramatically reduces "literal concept_name"
            # output and the hallucinated single-line responses we were seeing.
            prompt = (
                "Below are notes from a personal knowledge base. Each note has a "
                "short id in square brackets.\n\n"
                "EXTRACT 5-8 key concepts that connect multiple notes. Output ONE "
                "line per concept in this EXACT format (and nothing else):\n"
                "<concept name> | <comma-separated note ids>\n\n"
                "Example:\n"
                "Portfolio rebalancing | a1b2c3, d4e5f6\n"
                "Marcus Webb onboarding | abc123, def456, ghi789\n\n"
                "NOTES:\n\n"
                + "\n\n---\n\n".join(sample)
                + "\n\nCONCEPTS:\n"
            )
            stats_label.text = "Extracting concepts…"
            try:
                raw = await asyncio.to_thread(
                    model_manager.generate,
                    [{"role": "user", "content": prompt}],
                    None, None, 400, 0.3,
                )
                privacy_monitor.increment("local_inference_calls")
                raw = model_manager.strip_tool_tokens(raw)
            except Exception as e:
                stats_label.text = ""
                notify_error("Couldn't extract concepts — the model may "
                             "be busy. Try again in a moment.", e,
                             position="center")
                return

            g = state.get("graph") or graph_mod.build_graph(_shared._vector_store)
            existing_ids = {n["id"] for n in g["nodes"]}
            new_concepts = 0
            for line in raw.split("\n"):
                line = line.strip()
                if "|" not in line:
                    continue
                name, refs = line.split("|", 1)
                name = name.strip().strip("*-").strip()
                # Skip the literal placeholder Gemma sometimes echoes back, and
                # over-long names that are usually full sentences.
                if (not name or len(name) > 60
                        or name.lower() in ("concept_name", "concept name",
                                            "<concept name>", "<concept_name>")):
                    continue
                concept_id = f"concept::{name.lower().replace(' ', '_')}"
                # Collect valid refs first — skip the concept entirely if none
                # match existing notes, otherwise it spawns orphaned at origin.
                valid_refs = []
                for note_ref in refs.split(","):
                    nid = note_ref.strip()
                    if not nid or nid == concept_id:
                        continue
                    if nid in existing_ids and not nid.startswith("concept::"):
                        valid_refs.append(nid)
                    if len(valid_refs) >= 8:
                        break
                if not valid_refs:
                    continue
                if concept_id not in existing_ids:
                    g["nodes"].append({
                        "id": concept_id,
                        "label": name,
                        "category": "reference",
                        "priority": "medium",
                        "snippet": "",
                        "type": "concept",
                    })
                    existing_ids.add(concept_id)
                    new_concepts += 1
                for nid in valid_refs:
                    g["edges"].append({
                        "source": concept_id,
                        "target": nid,
                        "weight": 0.7,
                        "kind": "concept",
                    })
            g["stats"]["n_nodes"] = len(g["nodes"])
            g["stats"]["n_edges"] = len(g["edges"])
            graph_mod.save_cache(g)
            state["graph"] = g
            _render_graph(g)
            stats_label.text = (
                f"{g['stats']['n_nodes']} nodes · "
                f"{g['stats']['n_edges']} links · "
                f"{new_concepts} new concept(s)"
            )
            ui.notify(f"Added {new_concepts} concept nodes", type="positive", position="bottom")

        # ── Obsidian vault export (Phase 8) ──
        def export_vault():
            import tempfile
            from datetime import datetime
            g = state.get("graph") or graph_mod.build_graph(_shared._vector_store)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            out = Path(tempfile.gettempdir()) / f"noteminds-obsidian-{stamp}.zip"
            try:
                graph_mod.export_to_obsidian_zip(g, _shared._vector_store, out)
                ui.download(str(out), filename=out.name)
                ui.notify("Obsidian vault exported", type="positive", position="bottom")
            except Exception as e:
                notify_error("Couldn't export the vault.", e, position="center")

        # ── Goal creation dialog ──
        # Flow: user types title + description → on blur/auto we run a
        # semantic search to pre-fill a multi-select of related notes → user
        # tweaks → Save. The repository persists to goals.json; the graph
        # rebuilds so the new star node appears.
        goal_dialog = ui.dialog().props("persistent")
        goal_state = {"editing_id": None, "suggestions": []}
        with goal_dialog, ui.card().classes("p-5 bg-white").style("min-width:520px;"):
            ui.label("New goal").classes(
                "text-xl font-semibold text-stone-800"
            )
            ui.label(
                "Goals anchor a cluster of related notes. Type a title and a "
                "short description — Mnemo will suggest notes to link."
            ).classes("text-stone-500 text-sm")
            goal_title_in = ui.input(label="Title").props("outlined dense") \
                .classes("w-full")
            goal_desc_in = ui.textarea(label="Description (optional)") \
                .props("outlined autogrow").classes("w-full")

            ui.label("Suggested notes").classes(
                "text-stone-600 text-xs font-semibold mt-2"
            ).style("letter-spacing:0.06em;text-transform:uppercase;")
            suggest_status = ui.label(
                "Type a title to get suggestions."
            ).style("font-size:11px;color:var(--nm-text-3);font-style:italic;")
            suggest_container = ui.column().classes("w-full").style(
                "max-height:240px;overflow-y:auto;gap:4px;"
                "border:1px solid var(--nm-border);border-radius:8px;"
                "padding:8px;background:#FAF8F1;"
            )
            picked_ids: set = set()
            suggest_checkboxes: dict = {}  # note_id -> checkbox

            def _render_suggestions():
                suggest_container.clear()
                suggest_checkboxes.clear()
                with suggest_container:
                    if not goal_state["suggestions"]:
                        ui.label("No suggestions yet.").style(
                            "font-size:11px;color:var(--nm-text-3);"
                        )
                        return
                    g = state.get("graph") or {}
                    id_to_label = {n["id"]: n.get("label", n["id"])
                                   for n in g.get("nodes", [])}
                    for note_id, sim in goal_state["suggestions"]:
                        label = id_to_label.get(note_id, note_id[:12])
                        cb = ui.checkbox(
                            f"{label}  ·  {sim:.2f}",
                            value=(note_id in picked_ids),
                            on_change=lambda e, nid=note_id: (
                                picked_ids.add(nid) if e.value
                                else picked_ids.discard(nid)
                            ),
                        ).style("font-size:12px;")
                        suggest_checkboxes[note_id] = cb

            def _refresh_suggestions():
                title = (goal_title_in.value or "").strip()
                desc = (goal_desc_in.value or "").strip()
                if not title and not desc:
                    goal_state["suggestions"] = []
                    suggest_status.text = "Type a title to get suggestions."
                    _render_suggestions()
                    return
                try:
                    sugg = state["goals_repo"].suggest_links(
                        _shared._vector_store, title, desc, n_results=10,
                    )
                except Exception as e:
                    suggest_status.text = f"Suggestion failed: {e}"
                    return
                goal_state["suggestions"] = sugg
                # Auto-pick the strongest matches so the user starts with a
                # working set instead of an empty checklist.
                picked_ids.clear()
                for nid, sim in sugg:
                    if sim >= 0.45:
                        picked_ids.add(nid)
                suggest_status.text = (
                    f"{len(sugg)} suggestion(s) · "
                    f"{len(picked_ids)} pre-selected (≥ 0.45 similarity)"
                )
                _render_suggestions()

            goal_title_in.on("blur", lambda _e: _refresh_suggestions())
            goal_desc_in.on("blur", lambda _e: _refresh_suggestions())

            with ui.row().classes("w-full justify-end gap-2 mt-3"):
                ui.button("Cancel",
                          on_click=lambda: goal_dialog.close()).props("flat")
                ui.button("Suggest",
                          on_click=lambda: _refresh_suggestions()) \
                    .props("flat color=stone-7")
                ui.button("Save goal",
                          on_click=lambda: _save_goal()) \
                    .props("color=orange-9")

        def goal_dialog_open(editing_id: Optional[str] = None):
            goal_state["editing_id"] = editing_id
            picked_ids.clear()
            goal_state["suggestions"] = []
            if editing_id:
                g = state["goals_repo"].get(editing_id)
                if g:
                    goal_title_in.value = g.title
                    goal_desc_in.value = g.description
                    for nid in g.linked_note_ids:
                        picked_ids.add(nid)
            else:
                goal_title_in.value = ""
                goal_desc_in.value = ""
            suggest_status.text = "Type a title to get suggestions."
            _render_suggestions()
            goal_dialog.open()

        def _save_goal():
            title = (goal_title_in.value or "").strip()
            if not title:
                ui.notify("Title required", type="warning", position="bottom")
                return
            # Include any user-picked ids that weren't in the suggestion list
            linked = list(picked_ids)
            try:
                if goal_state["editing_id"]:
                    state["goals_repo"].update(
                        goal_state["editing_id"],
                        title=title,
                        description=goal_desc_in.value or "",
                        linked_note_ids=linked,
                    )
                    ui.notify("Goal updated", type="positive", position="bottom")
                else:
                    state["goals_repo"].create(
                        title=title,
                        description=goal_desc_in.value or "",
                        linked_note_ids=linked,
                    )
                    ui.notify("Goal created", type="positive", position="bottom")
                goal_dialog.close()
                rebuild_graph()
            except Exception as e:
                notify_error("Couldn't save that goal.", e, position="center")

        # ── Voice navigation (Phase 10) ──
        # MediaRecorder-based: browser records audio, POSTs the blob to
        # /_nm/voice_command, Whisper transcribes, a ui.timer poller picks
        # up the result and runs _interpret_voice_command.
        voice_nav_dialog = ui.dialog().props("persistent")
        with voice_nav_dialog, ui.card().classes("p-5 max-w-md w-full bg-white"):
            ui.label("Voice navigation").classes(
                "text-xl font-semibold text-stone-800"
            )
            ui.label(
                'Record a command like "show me my health cluster", '
                '"focus on meetings", or "navigate to Marcus".'
            ).classes("text-stone-500 text-sm")

            ui.html("""
            <div class="flex gap-2 mt-3">
              <button id="nm-rec-start" class="bg-orange-600 hover:bg-orange-700
                      text-white px-4 py-2 rounded-lg font-medium">
                Start recording
              </button>
              <button id="nm-rec-stop"  class="bg-stone-200 hover:bg-stone-300
                      text-stone-700 px-4 py-2 rounded-lg font-medium" disabled>
                Stop and transcribe
              </button>
            </div>
            <div id="nm-rec-status" class="text-stone-500 text-xs italic mt-2">
              Idle.
            </div>
            """)

            transcript_label = ui.label("").classes(
                "text-stone-700 text-sm font-mono mt-2"
            )

            with ui.row().classes("w-full justify-end gap-2 mt-3"):
                ui.button("Close",
                          on_click=lambda: voice_nav_dialog.close()) \
                    .props("flat")

        # MediaRecorder JS — wired once per page load
        ui.add_body_html("""
        <script>
        (function() {
            if (window.__nmVoiceWired) return;
            window.__nmVoiceWired = true;
            let mediaRecorder = null;
            let chunks = [];
            document.addEventListener('click', async function(ev) {
                if (ev.target && ev.target.id === 'nm-rec-start') {
                    try {
                        const stream = await navigator.mediaDevices.getUserMedia({audio: true});
                        chunks = [];
                        mediaRecorder = new MediaRecorder(stream, {mimeType: 'audio/webm'});
                        mediaRecorder.ondataavailable = e => chunks.push(e.data);
                        mediaRecorder.onstop = async () => {
                            const blob = new Blob(chunks, {type: 'audio/webm'});
                            const fd = new FormData();
                            fd.append('audio', blob, 'rec.webm');
                            document.getElementById('nm-rec-status').textContent =
                                'Transcribing with Whisper…';
                            const r = await fetch('/_nm/voice_command', {method: 'POST', body: fd});
                            const j = await r.json();
                            document.getElementById('nm-rec-status').textContent =
                                j.ok ? ('Heard: "' + j.transcript + '"') : ('Error: ' + j.error);
                            stream.getTracks().forEach(t => t.stop());
                        };
                        mediaRecorder.start();
                        document.getElementById('nm-rec-status').textContent = 'Recording…';
                        document.getElementById('nm-rec-start').disabled = true;
                        document.getElementById('nm-rec-stop').disabled = false;
                    } catch (e) {
                        document.getElementById('nm-rec-status').textContent =
                            'Microphone error: ' + e.message;
                    }
                }
                if (ev.target && ev.target.id === 'nm-rec-stop') {
                    if (mediaRecorder && mediaRecorder.state !== 'inactive') {
                        mediaRecorder.stop();
                        document.getElementById('nm-rec-start').disabled = false;
                        document.getElementById('nm-rec-stop').disabled = true;
                    }
                }
            });
        })();
        </script>
        """)

        # Polling: pick up transcript when the endpoint stashes a new version
        voice_track = {"version_seen": _voice_command_state["version"]}

        def _poll_voice():
            v = _voice_command_state["version"]
            if v != voice_track["version_seen"]:
                voice_track["version_seen"] = v
                text = _voice_command_state["transcript"]
                transcript_label.text = f"Heard: \"{text}\""
                _interpret_voice_command(text)

        # 2s, not 0.5s — voice commands fire seconds apart at best; 500ms
        # polling ran constantly across all tabs for a rarely-used feature.
        ui.timer(2.0, _poll_voice)

        def _interpret_voice_command(text: str):
            """Map a transcribed phrase to a Cytoscape focus action.

            Strategy (rule-based, no LLM round-trip — voice nav must feel instant):
              1. Search for a category keyword (todo/health/meeting/…) → fit cluster
              2. Otherwise search node labels by fuzzy substring → fit matches
              3. If nothing matches, surface a notify
            """
            if not text or not text.strip():
                voice_status.text = "Nothing heard."
                return

            t = text.lower().strip()
            target_ids: list = []
            target_name = ""

            # 1. Category cluster
            for cat in config.NOTE_CATEGORIES:
                if cat in t or config.CATEGORY_LABELS.get(cat, "").lower() in t:
                    target_ids = state["graph"].get("clusters", {}).get(cat, [])
                    target_name = f"{cat} cluster ({len(target_ids)} notes)"
                    break

            # 2. Substring match on node labels
            if not target_ids:
                tokens = [w for w in t.replace(",", " ").split()
                          if len(w) > 2 and w not in {
                              "show", "me", "my", "the", "find", "focus", "on",
                              "go", "to", "open", "navigate", "where", "is",
                              "what", "about", "with", "and",
                          }]
                for n in state["graph"].get("nodes", []):
                    label = n.get("label", "").lower()
                    if any(tok in label for tok in tokens):
                        target_ids.append(n["id"])
                if target_ids:
                    target_name = (
                        f"{len(target_ids)} matching note(s) for "
                        + ", ".join(tokens[:3])
                    )

            if not target_ids:
                voice_status.text = (
                    f"No graph match for \"{text}\". Try a category name."
                )
                voice_nav_dialog.close()
                return

            voice_status.text = f"Focusing on {target_name}"
            voice_nav_dialog.close()

            ids_js = json.dumps(target_ids)
            ui.run_javascript(f"""
            (function() {{
                const cy = window.__nmCy;
                if (!cy) return;
                const ids = {ids_js};
                const eles = cy.collection();
                ids.forEach(id => {{
                    const node = cy.getElementById(id);
                    if (node && node.length) eles.merge(node);
                }});
                if (eles.length === 0) return;
                // Reset previous highlight, then mark new
                cy.nodes().removeClass('highlighted');
                eles.addClass('highlighted');
                // Animate camera to fit the matched set
                cy.animate({{
                    fit: {{ eles: eles, padding: 80 }},
                    duration: 700,
                    easing: 'ease-in-out-cubic',
                }});
            }})();
            """)

        # Initial render: build if no cache, otherwise show cached
        if not state["graph"] or not state["graph"].get("nodes"):
            rebuild_graph()
        else:
            _render_graph(state["graph"])


# ── Tab: Settings & Export ───────────────────────────────────────────────────
