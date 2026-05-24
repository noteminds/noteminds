"""
Tab: archive.

Table view over NoteRepository.list() with filters (category, tag, status,
date range), bulk actions (archive / delete / recategorize / add tags), and
inline-edit for note titles. Any mutating action triggers the graph rebuild
hook so the Cytoscape view stays in sync.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Optional

from nicegui import ui

import config
import graph as graph_mod
from repositories import NoteRepository
from schemas import Note

from ui_pkg import state as _shared
from ui_pkg.widgets import _html_escape, _cat_class, render_related_rows, notify_error


def __getattr__(name):
    if name in ("_agent", "_vector_store", "_deck", "_GRAPH_REBUILD_HOOK"):
        return getattr(_shared, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


_STATUS_OPTIONS = {
    "active": "Active",
    "archived": "Archived",
    "deleted": "Deleted (trash)",
    "all": "All",
}


def _fmt_date(dt: Optional[datetime]) -> str:
    if not dt:
        return ""
    try:
        return dt.astimezone().strftime("%b %d, %Y")
    except Exception:
        return ""


def _parse_date(s: str) -> Optional[date]:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s).date()
    except Exception:
        return None


def build_archive_tab():
    """Archive tab — bulk management surface for the whole note library."""

    state = {
        "notes": [],          # list[Note] after filtering
        "selected": set(),    # selected note ids
        "filters": {
            "status": "active",
            "category": "",   # "" → all
            "tag": "",        # comma-list, AND match
            "from": "",       # iso date
            "to": "",         # iso date
        },
        "editing": None,      # note_id whose title is being edited
    }

    def _repo() -> NoteRepository:
        return NoteRepository(_shared._vector_store)

    # ── Note-detail dialog (Phase: Related-pane in Archive) ────────────────
    # Built once and reused across row clicks — the body container is cleared
    # and re-rendered each time so clicking a related row inside the dialog
    # navigates without spawning a second modal.
    detail_dialog = ui.dialog()
    detail_body: dict = {"el": None}
    with detail_dialog:
        with ui.card().classes("nm-card").style(
            "min-width:520px;max-width:680px;max-height:80vh;"
            "overflow:auto;padding:0;"
        ):
            detail_body["el"] = ui.column().classes("w-full").style(
                "gap:0;padding:0;"
            )

    def _open_note_dialog(note_id: str):
        """Hydrate and open the detail dialog for one note.

        Reads the note straight from ChromaDB (so we see the most current text
        without round-tripping through the repo), then renders the related
        notes from graph.json. Clicking a related row re-hydrates this same
        dialog for that note."""
        try:
            got = _shared._vector_store.notes_col.get(
                ids=[note_id], include=["documents", "metadatas"]
            )
            if not got.get("ids"):
                ui.notify("Note not found", type="warning", position="bottom")
                return
            doc = got["documents"][0] or ""
            meta = got["metadatas"][0] or {}
        except Exception as e:
            notify_error("Couldn't open that note.", e)
            return

        cat_raw = meta.get("category", "reference")
        cat_slot = _cat_class(cat_raw)
        title = (
            meta.get("source_title") or meta.get("title")
            or meta.get("summary", "")[:80] or "(untitled)"
        )
        priority = meta.get("priority", "medium")
        status = meta.get("status", "active")
        created = meta.get("created_at") or meta.get("date") or ""
        date_short = ""
        try:
            if created:
                date_short = datetime.fromisoformat(created).strftime("%b %d, %Y")
        except Exception:
            pass

        body = detail_body["el"]
        body.clear()
        with body:
            # Header
            with ui.element("div").style(
                "padding:18px 22px;border-bottom:1px solid var(--nm-border);"
            ):
                with ui.row().classes("items-center no-wrap w-full").style(
                    "gap:8px;"
                ):
                    ui.html(
                        f'<span class="nm-badge nm-cat--{cat_slot}" '
                        f'style="font-size:10px;text-transform:uppercase;'
                        f'letter-spacing:0.06em;">{_html_escape(cat_raw)}</span>'
                        f'<span class="nm-badge nm-badge--neutral" '
                        f'style="font-size:10px;text-transform:uppercase;'
                        f'letter-spacing:0.06em;margin-left:4px;">'
                        f'{_html_escape(priority)}</span>'
                    )
                    ui.space()
                    ui.button(
                        icon="close", on_click=detail_dialog.close
                    ).props("flat dense round size=sm color=stone-7")
                ui.html(
                    f'<div style="font-weight:600;font-size:18px;'
                    f'margin-top:10px;color:var(--nm-text);">'
                    f'{_html_escape(title)}</div>'
                )
                meta_bits = []
                if date_short:
                    meta_bits.append(
                        '<span><span class="material-icons" style="font-size:'
                        '11px;vertical-align:-1px;">schedule</span> '
                        f'{_html_escape(date_short)}</span>'
                    )
                meta_bits.append(
                    f'<span>{len((doc or "").split())} words</span>'
                )
                meta_bits.append(
                    f'<span style="color:var(--nm-text-3);">{_html_escape(status)}</span>'
                )
                ui.html(
                    '<div style="display:flex;gap:10px;font-size:11px;'
                    'color:var(--nm-text-3);margin-top:4px;align-items:center;">'
                    + '<span>·</span>'.join(meta_bits)
                    + '</div>'
                )

            # Content
            with ui.element("div").style("padding:18px 22px;"):
                ui.html(
                    '<div style="font-size:10px;color:var(--nm-text-3);'
                    "text-transform:uppercase;letter-spacing:0.08em;"
                    'font-weight:600;margin-bottom:6px;">Content</div>'
                    '<div style="color:var(--nm-text-2);font-size:13px;'
                    f'line-height:1.6;white-space:pre-wrap;">'
                    f'{_html_escape(doc)}</div>'
                )

            # Related notes
            with ui.element("div").style(
                "padding:14px 22px 18px;"
                "border-top:1px solid var(--nm-border);"
            ):
                ui.html(
                    '<div style="font-size:10px;color:var(--nm-text-3);'
                    "text-transform:uppercase;letter-spacing:0.08em;"
                    'font-weight:600;margin-bottom:8px;">Related notes</div>'
                )
                rel_wrap = ui.column().classes("w-full").style("gap:6px;")
                g = graph_mod.load_cache()
                with rel_wrap:
                    if not g:
                        ui.html(
                            '<div style="color:var(--nm-text-3);font-size:12px;'
                            'font-style:italic;">No graph yet. Open the Graph '
                            'tab and click Rebuild — neighbours will show up '
                            'here next time.</div>'
                        )
                    else:
                        render_related_rows(
                            note_id, g, on_click=_open_note_dialog,
                            empty_message=("No links yet — try adding more "
                                           "notes on this topic."),
                        )

        detail_dialog.open()

    def _trigger_graph_rebuild():
        hook = _shared._GRAPH_REBUILD_HOOK
        if hook:
            try:
                hook()
            except Exception:
                pass

    # ── PageHead ───────────────────────────────────────────────────────────
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Archive</div>'
                '<div class="nm-page-head__sub">Browse, filter, and bulk-manage '
                'every note in your library.</div>'
            )
        with ui.element("div").classes("nm-page-head__actions"):
            count_html = ui.html("")

    # ── Filter bar ─────────────────────────────────────────────────────────
    with ui.element("div").classes("nm-card").style(
        "padding:14px 16px; margin-bottom:14px;"
    ):
        with ui.row().classes("items-end no-wrap").style("gap:12px; width:100%;"):
            status_sel = (
                ui.select(
                    options=_STATUS_OPTIONS,
                    value="active",
                    label="Status",
                )
                .props("dense outlined options-dense")
                .style("min-width:140px;")
            )
            cat_options = {"": "All categories"} | {
                c: config.CATEGORY_LABELS.get(c, c) for c in config.NOTE_CATEGORIES
            }
            cat_sel = (
                ui.select(options=cat_options, value="", label="Category")
                .props("dense outlined options-dense")
                .style("min-width:180px;")
            )
            tag_in = (
                ui.input(label="Tags (comma-separated)")
                .props("dense outlined clearable")
                .style("min-width:200px;")
            )
            from_in = (
                ui.input(label="From (YYYY-MM-DD)")
                .props("dense outlined clearable")
                .style("min-width:160px;")
            )
            to_in = (
                ui.input(label="To (YYYY-MM-DD)")
                .props("dense outlined clearable")
                .style("min-width:160px;")
            )
            ui.space()
            ui.button(icon="refresh", on_click=lambda: _reload()).props(
                "flat dense round"
            ).tooltip("Reload")

    # ── Bulk-action toolbar (hidden until selection) ───────────────────────
    bulk_bar = ui.element("div").classes("nm-card").style(
        "padding:10px 14px; margin-bottom:14px; display:none;"
        "background:var(--nm-bg-elev); border:1px solid var(--nm-accent);"
    )
    with bulk_bar:
        with ui.row().classes("items-center no-wrap").style("gap:10px; width:100%;"):
            sel_label = ui.html("")
            ui.space()
            ui.button("Archive", icon="archive",
                      on_click=lambda: _bulk_set_status("archived")) \
                .props("flat dense")
            ui.button("Restore", icon="unarchive",
                      on_click=lambda: _bulk_set_status("active")) \
                .props("flat dense")
            ui.button("Delete", icon="delete",
                      on_click=lambda: _bulk_set_status("deleted")) \
                .props("flat dense color=negative")
            recat_sel = (
                ui.select(
                    options={c: config.CATEGORY_LABELS.get(c, c)
                             for c in config.NOTE_CATEGORIES},
                    label="Recategorize",
                )
                .props("dense outlined options-dense")
                .style("min-width:170px;")
            )
            ui.button("Apply", icon="check",
                      on_click=lambda: _bulk_recategorize(recat_sel.value)) \
                .props("flat dense")
            tags_in = (
                ui.input(label="Add tags")
                .props("dense outlined")
                .style("min-width:160px;")
            )
            ui.button("Add", icon="local_offer",
                      on_click=lambda: _bulk_add_tags(tags_in.value or "")) \
                .props("flat dense")
            ui.button(icon="close", on_click=lambda: _clear_selection()) \
                .props("flat dense round").tooltip("Clear selection")

    # ── Table container ────────────────────────────────────────────────────
    table_wrap = ui.column().classes("w-full").style("gap:0;")

    # ── Helpers ────────────────────────────────────────────────────────────
    def _matches(note: Note) -> bool:
        f = state["filters"]
        cat = f["category"]
        if cat and note.category != cat:
            return False
        tag_q = (f["tag"] or "").strip().lower()
        if tag_q:
            wanted = [t.strip() for t in tag_q.split(",") if t.strip()]
            have = {t.lower() for t in (note.tags or [])}
            if not all(t in have for t in wanted):
                return False
        d_from = _parse_date(f["from"])
        d_to = _parse_date(f["to"])
        if d_from or d_to:
            try:
                ndt = note.created_at.date()
            except Exception:
                ndt = None
            if d_from and (ndt is None or ndt < d_from):
                return False
            if d_to and (ndt is None or ndt > d_to):
                return False
        return True

    def _reload():
        st = state["filters"]["status"]
        if st == "all":
            notes = _repo().list(status=None, include_deleted=True)
        elif st == "deleted":
            notes = _repo().list(status="deleted", include_deleted=True)
        else:
            notes = _repo().list(status=st)
        notes = [n for n in notes if _matches(n)]
        notes.sort(key=lambda n: n.created_at, reverse=True)
        state["notes"] = notes
        # Drop any selections that filtered out
        visible = {n.id for n in notes}
        state["selected"] = {nid for nid in state["selected"] if nid in visible}
        _render()

    def _clear_selection():
        state["selected"] = set()
        state["editing"] = None
        _render()

    def _toggle_select(nid: str, on: bool):
        if on:
            state["selected"].add(nid)
        else:
            state["selected"].discard(nid)
        _render_bulk_bar()
        _render_select_all()

    def _toggle_all(on: bool):
        if on:
            state["selected"] = {n.id for n in state["notes"]}
        else:
            state["selected"] = set()
        _render()

    def _bulk_set_status(status: str):
        ids = list(state["selected"])
        if not ids:
            return
        repo = _repo()
        ok = 0
        for nid in ids:
            try:
                if repo.set_status(nid, status):
                    ok += 1
            except Exception:
                pass
        ui.notify(f"Updated {ok} note{'s' if ok != 1 else ''} → {status}",
                  position="bottom")
        _trigger_graph_rebuild()
        state["selected"] = set()
        _reload()

    def _bulk_recategorize(category: Optional[str]):
        if not category:
            ui.notify("Pick a category first", type="warning", position="bottom")
            return
        ids = list(state["selected"])
        if not ids:
            return
        repo = _repo()
        ok = 0
        for nid in ids:
            try:
                if repo.update_category(nid, category, by_user=True):
                    ok += 1
            except Exception:
                pass
        ui.notify(f"Recategorized {ok} → {category}", position="bottom")
        _trigger_graph_rebuild()
        _reload()

    def _bulk_add_tags(tags_csv: str):
        new_tags = [t.strip().lower() for t in (tags_csv or "").split(",")
                    if t.strip()]
        if not new_tags:
            ui.notify("Enter at least one tag", type="warning", position="bottom")
            return
        ids = list(state["selected"])
        if not ids:
            return
        repo = _repo()
        ok = 0
        for nid in ids:
            try:
                note = repo.get(nid)
                if note is None:
                    continue
                merged = list(dict.fromkeys((note.tags or []) + new_tags))
                note.tags = merged
                repo.save(note)
                ok += 1
            except Exception:
                pass
        ui.notify(f"Tagged {ok} note{'s' if ok != 1 else ''}", position="bottom")
        _trigger_graph_rebuild()
        _reload()

    def _save_title(nid: str, new_title: str):
        title = (new_title or "").strip()[:80]
        if not title:
            ui.notify("Title can't be empty", type="warning", position="bottom")
            return
        try:
            note = _repo().get(nid)
            if note is None:
                return
            if title == note.title:
                state["editing"] = None
                _render()
                return
            note.title = title
            _repo().save(note)
            ui.notify("Title updated", position="bottom")
        except Exception as e:
            notify_error("Couldn't save your changes.", e)
            return
        state["editing"] = None
        _trigger_graph_rebuild()
        _reload()

    # ── Rendering ──────────────────────────────────────────────────────────
    select_all_cb: dict = {"el": None}

    def _render_select_all():
        if select_all_cb["el"] is None:
            return
        total = len(state["notes"])
        sel = len(state["selected"])
        select_all_cb["el"].value = (total > 0 and sel == total)

    def _render_bulk_bar():
        n = len(state["selected"])
        if n == 0:
            bulk_bar.style("display:none;")
        else:
            bulk_bar.style(
                "display:block; padding:10px 14px; margin-bottom:14px;"
                "background:var(--nm-bg-elev); border:1px solid var(--nm-accent);"
            )
            sel_label.set_content(
                f'<strong style="color:var(--nm-accent);">{n}</strong> '
                f'selected'
            )

    def _render():
        # Update count chip in the page head
        count_html.set_content(
            '<span class="nm-mono" style="color:var(--nm-text-3);font-size:12px;">'
            f'{len(state["notes"])} note{"" if len(state["notes"]) == 1 else "s"}'
            '</span>'
        )

        table_wrap.clear()
        _render_bulk_bar()

        with table_wrap:
            # Header row
            with ui.element("div").classes("nm-card").style(
                "padding:0; overflow:hidden;"
            ):
                with ui.row().classes("items-center no-wrap").style(
                    "gap:0; padding:10px 14px;"
                    "background:var(--nm-bg-elev);"
                    "border-bottom:1px solid var(--nm-border);"
                    "font-size:11px; color:var(--nm-text-3);"
                    "text-transform:uppercase; letter-spacing:0.06em;"
                    "font-weight:600;"
                ):
                    cb = ui.checkbox(
                        on_change=lambda e: _toggle_all(bool(e.value))
                    ).props("dense").style("margin-right:8px;")
                    select_all_cb["el"] = cb
                    ui.html('<div style="flex:2;min-width:0;">Title</div>')
                    ui.html('<div style="flex:1;min-width:0;">Category</div>')
                    ui.html('<div style="flex:1.4;min-width:0;">Tags</div>')
                    ui.html('<div style="width:90px;">Status</div>')
                    ui.html('<div style="width:110px;">Created</div>')
                    ui.html('<div style="width:60px;text-align:right;">Actions</div>')
                _render_select_all()

                # Body
                if not state["notes"]:
                    ui.html(
                        '<div class="nm-empty" style="padding:32px 16px;">'
                        '<div class="nm-empty__icon">'
                        '<span class="material-icons" style="font-size:40px;">'
                        'inventory_2</span></div>'
                        '<div class="nm-empty__title">No notes match</div>'
                        '<div class="nm-empty__hint">Try widening filters or '
                        'switching status to All.</div>'
                        '</div>'
                    )
                else:
                    for note in state["notes"]:
                        _render_row(note)

    def _render_row(note: Note):
        nid = note.id
        is_selected = nid in state["selected"]
        is_editing = state["editing"] == nid
        cat_slot = _cat_class(note.category)
        with ui.row().classes("items-center no-wrap").style(
            "gap:0; padding:10px 14px;"
            "border-bottom:1px solid var(--nm-border);"
            + ("background:rgba(201,100,66,0.06);" if is_selected else "")
        ):
            ui.checkbox(
                value=is_selected,
                on_change=lambda e, _nid=nid: _toggle_select(_nid, bool(e.value)),
            ).props("dense").style("margin-right:8px;")

            # Title cell — inline edit, or clickable label that opens the
            # detail dialog (full content + related notes).
            with ui.element("div").style("flex:2;min-width:0;"):
                if is_editing:
                    inp = (
                        ui.input(value=note.title)
                        .props("dense outlined autofocus")
                        .style("width:100%;")
                    )
                    inp.on(
                        "keydown.enter",
                        lambda _e=None, _nid=nid, _i=inp: _save_title(_nid, _i.value),
                    )
                    inp.on(
                        "blur",
                        lambda _e=None, _nid=nid, _i=inp: _save_title(_nid, _i.value),
                    )
                    inp.on(
                        "keydown.escape",
                        lambda _e=None: (state.update(editing=None), _render()),
                    )
                else:
                    title_el = ui.element("div").style(
                        "font-weight:600;font-size:14px;color:var(--nm-text);"
                        "white-space:nowrap;overflow:hidden;"
                        "text-overflow:ellipsis;cursor:pointer;"
                    )
                    with title_el:
                        ui.html(_html_escape(note.title))
                    title_el.on(
                        "click",
                        lambda _e=None, _nid=nid: _open_note_dialog(_nid),
                    )

            # Category
            ui.html(
                f'<div style="flex:1;min-width:0;">'
                f'<span class="nm-badge nm-cat--{cat_slot}" '
                f'style="text-transform:uppercase;letter-spacing:0.06em;'
                f'font-size:10px;">{_html_escape(note.category)}</span>'
                f'</div>'
            )

            # Tags (truncated)
            tag_html = ""
            for t in (note.tags or [])[:4]:
                tag_html += (
                    f'<span class="nm-badge nm-badge--neutral" '
                    f'style="font-size:10px;margin-right:4px;">'
                    f'#{_html_escape(t)}</span>'
                )
            if len(note.tags or []) > 4:
                tag_html += (
                    f'<span style="color:var(--nm-text-3);font-size:11px;">'
                    f'+{len(note.tags) - 4}</span>'
                )
            if not tag_html:
                tag_html = (
                    '<span style="color:var(--nm-text-3);font-size:11px;">—</span>'
                )
            ui.html(
                f'<div style="flex:1.4;min-width:0;overflow:hidden;'
                f'white-space:nowrap;text-overflow:ellipsis;">{tag_html}</div>'
            )

            # Status
            status_color = {
                "active": "var(--nm-success)",
                "archived": "var(--nm-text-3)",
                "deleted": "var(--nm-danger)",
            }.get(note.status, "var(--nm-text-3)")
            ui.html(
                f'<div style="width:90px;font-size:12px;color:{status_color};">'
                f'{_html_escape(note.status)}</div>'
            )

            # Created
            ui.html(
                f'<div style="width:110px;color:var(--nm-text-3);font-size:12px;">'
                f'{_html_escape(_fmt_date(note.created_at))}</div>'
            )

            # Actions
            with ui.element("div").style(
                "width:60px;display:flex;justify-content:flex-end;gap:2px;"
            ):
                ui.button(
                    icon="edit",
                    on_click=lambda _e=None, _nid=nid: (
                        state.update(editing=_nid), _render()
                    ),
                ).props("flat dense round size=sm").tooltip("Edit title")

    # ── Filter wiring ──────────────────────────────────────────────────────
    def _on_filter_change(_e=None):
        state["filters"]["status"] = status_sel.value or "active"
        state["filters"]["category"] = cat_sel.value or ""
        state["filters"]["tag"] = tag_in.value or ""
        state["filters"]["from"] = from_in.value or ""
        state["filters"]["to"] = to_in.value or ""
        _reload()

    status_sel.on("update:model-value", _on_filter_change)
    cat_sel.on("update:model-value", _on_filter_change)
    tag_in.on("update:model-value", _on_filter_change)
    from_in.on("update:model-value", _on_filter_change)
    to_in.on("update:model-value", _on_filter_change)

    # Initial load (deferred so vector_store is wired up by the time we run)
    ui.timer(0.05, _reload, once=True)
    # Auto-refresh so notes/contacts created from the chat tab appear here
    # too. 30s, not 5s — the timer ticks even on other tabs and the archive
    # rarely changes mid-session; 5s was 6× the necessary load.
    ui.timer(30.0, _reload)
