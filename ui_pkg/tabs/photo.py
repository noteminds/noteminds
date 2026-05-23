"""
Tab: photo. Extracted from app.py.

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
    demo_lock_card,
)
from ui_pkg.state import _graph_click_state, _voice_command_state




def build_photo_tab():
    """Demo-aware wrapper. Photo capture is locked in demo mode."""
    container = ui.column().classes("w-full").style("gap:0;")

    def _render():
        container.clear()
        with container:
            if _shared.is_demo():
                demo_lock_card(
                    "Photo capture",
                    "Activate a license to turn whiteboard photos and "
                    "handwriting into structured notes.",
                )
            else:
                _build_photo_tab_body()

    _shared.register_license_observer(_render)
    _render()


def _build_photo_tab_body():
    """Port of design_handoff_noteminds_v1/prototype/tabs/photo.jsx.

    Empty state = 360 px dashed drop-zone (coral on drag-over).
    Loaded state = Before / After 1fr 1fr grid + bottom action bar.
    Falls back to text-only when no mmproj GGUF is present."""
    state = {"image_path": None, "image_name": "", "image_size": 0,
             "busy": False, "result": None, "elapsed_ms": 0}

    # Detect mmproj availability (graceful text-only fallback otherwise)
    has_mmproj = False
    try:
        has_mmproj = Path(model_manager.MMPROJ_PATH).exists()
    except Exception:
        has_mmproj = False

    # ── PageHead ──
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Photo to structured note</div>'
                '<div class="nm-page-head__sub">Drop a whiteboard photo, '
                "screenshot, or handwriting. Mnemo extracts text, structure, "
                "and tags.</div>"
            )
        with ui.element("div").classes("nm-page-head__actions"):
            if not has_mmproj:
                ui.html(
                    '<span class="nm-badge nm-badge--warn">'
                    '<span class="material-icons" style="font-size:10px;">'
                    "warning</span> mmproj not found — text-only fallback"
                    "</span>"
                )

    # ── Empty (drop-zone) state ──
    empty_wrap = ui.element("div").classes("nm-card").style(
        "padding:0;overflow:hidden;"
    )
    # ── Loaded (before/after) state ──
    loaded_wrap = ui.column().classes("w-full").style(
        "gap:16px;display:none;"
    )

    # ── Build empty state (drop-zone) ──
    with empty_wrap:
        # NiceGUI's ui.upload renders Quasar's q-uploader; wrap it in a dashed
        # zone via the surrounding div. The uploader's auto_upload posts the
        # file to handle_upload immediately.
        with ui.element("div").style(
            "min-height:360px;border:2px dashed var(--nm-border-strong);"
            "border-radius:14px;margin:16px;display:flex;flex-direction:column;"
            "align-items:center;justify-content:center;text-align:center;"
            "padding:24px;background:var(--nm-bg-soft);"
            "transition:all 160ms;"
        ) as drop_zone:
            ui.html(
                '<span class="material-icons" '
                'style="font-size:56px;color:var(--nm-text-3);'
                'opacity:0.5;">photo_camera</span>'
                '<div style="font-size:18px;font-weight:600;margin-top:12px;'
                'color:var(--nm-text);">Drop a photo here</div>'
                '<div style="color:var(--nm-text-3);font-size:13px;'
                'margin-top:4px;">or click below to browse  ·  PNG, JPG, '
                "HEIC up to 10 MB</div>"
            )
            upload_widget = ui.upload(
                label="Choose file",
                on_upload=lambda e: asyncio.create_task(handle_upload(e)),
                auto_upload=True,
            ).props("accept='image/*' flat").classes("mt-3").style(
                "max-width:200px;"
            )

    # ── Build loaded state (Before / After + action bar) ──
    with loaded_wrap:
        with ui.element("div").style(
            "display:grid;grid-template-columns:1fr 1fr;gap:16px;width:100%;"
        ):
            # Before card
            with ui.element("div").classes("nm-card").style(
                "padding:0;overflow:hidden;"
            ):
                with ui.row().classes("w-full no-wrap items-center").style(
                    "padding:10px 16px;border-bottom:1px solid var(--nm-border);"
                    "justify-content:space-between;"
                ):
                    before_meta_html = ui.html("")
                    ui.button(icon="close",
                              on_click=lambda: _discard()) \
                        .props("flat dense round size=sm color=stone-7") \
                        .tooltip("Remove")
                with ui.element("div").style(
                    "aspect-ratio:4/3;background:#F1EFE6;position:relative;"
                    "overflow:hidden;"
                ):
                    preview_img = ui.image("").classes("w-full h-full").style(
                        "object-fit:contain;"
                    )
                    ui.html(
                        '<div style="position:absolute;left:10px;bottom:10px;'
                        "background:rgba(255,255,255,0.9);padding:4px 10px;"
                        "border-radius:6px;font-size:11px;"
                        "color:var(--nm-text-3);font-weight:600;\">BEFORE</div>"
                    )

            # After card
            with ui.element("div").classes("nm-card").style(
                "padding:0;overflow:hidden;"
            ):
                with ui.row().classes("w-full no-wrap items-center").style(
                    "padding:10px 16px;border-bottom:1px solid var(--nm-border);"
                    "justify-content:space-between;"
                ):
                    after_header_html = ui.html(
                        '<div style="display:flex;align-items:center;gap:8px;">'
                        '<span class="material-icons" '
                        'style="font-size:14px;color:var(--nm-accent);">'
                        "auto_fix_high</span>"
                        '<span style="font-weight:600;font-size:13px;">'
                        "Structured output</span></div>"
                    )
                    after_time_html = ui.html(
                        '<span style="font-size:11px;color:var(--nm-text-3);">'
                        "—</span>"
                    )
                with ui.element("div").style(
                    "padding:16px;font-size:13px;line-height:1.6;"
                    "position:relative;min-height:240px;"
                ):
                    ui.html(
                        '<div style="position:absolute;right:16px;top:16px;'
                        "font-size:11px;color:var(--nm-text-3);"
                        "background:var(--nm-bg-soft);padding:2px 8px;"
                        "border-radius:6px;font-weight:600;\">AFTER</div>"
                    )
                    after_body = ui.html(
                        '<div style="color:var(--nm-text-3);font-size:13px;">'
                        "Click <strong>Process</strong> to extract text and "
                        "structure from the image.</div>"
                    )

        # Action bar
        with ui.element("div").style(
            "display:flex;justify-content:space-between;align-items:center;"
            "padding:12px 16px;background:var(--nm-bg-elev);"
            "border:1px solid var(--nm-border);border-radius:12px;"
        ):
            confidence_html = ui.html(
                '<div style="font-size:13px;color:var(--nm-text-2);">'
                "Upload a photo to begin. Mnemo runs vision locally on the "
                "GPU — nothing leaves this machine.</div>"
            )
            with ui.row().classes("no-wrap").style("gap:8px;"):
                ui.button("Discard",
                          on_click=lambda: _discard()) \
                    .props("flat color=stone-7")
                process_btn = ui.button("Process", icon="auto_fix_high",
                                        on_click=lambda: asyncio.create_task(
                                            _process()
                                        )) \
                    .props("color=orange-9")
                save_btn = ui.button("Save note", icon="check",
                                     on_click=lambda: _save_note()) \
                    .props("color=orange-9").classes("nm-hidden")

    # ── Helpers ──
    def _show_loaded():
        empty_wrap.style("display:none;")
        loaded_wrap.style("gap:16px;display:flex;flex-direction:column;")

    def _show_empty():
        empty_wrap.style("display:block;")
        loaded_wrap.style("gap:16px;display:none;")

    def _discard():
        state["image_path"] = None
        state["image_name"] = ""
        state["result"] = None
        save_btn.classes(add="nm-hidden")
        _show_empty()
        ui.notify("Discarded", position="bottom")

    async def handle_upload(e):
        try:
            suffix = Path(e.name).suffix or ".png"
            uploads_dir = config.UPLOADS_DIR
            uploads_dir.mkdir(parents=True, exist_ok=True)
            from datetime import datetime as _dt
            stamp = _dt.now().strftime("%Y%m%d-%H%M%S-%f")[:21]
            dst = uploads_dir / f"photo_{stamp}{suffix}"
            data = e.content.read()
            if not data:
                fobj = getattr(e.content, "file", None) or getattr(e, "file", None)
                if fobj is not None:
                    try:
                        fobj.seek(0)
                    except Exception:
                        pass
                    data = fobj.read()
            if not data:
                raise ValueError("uploaded file is empty")
            dst.write_bytes(data)
            state["image_path"] = str(dst)
            state["image_name"] = e.name
            state["image_size"] = len(data)
            preview_img.set_source(str(dst))
            kb = len(data) // 1024
            size_label = (f"{kb} KB" if kb < 1024
                          else f"{kb / 1024:.1f} MB")
            before_meta_html.set_content(
                '<div style="display:flex;align-items:center;gap:8px;">'
                '<span class="material-icons" '
                'style="font-size:14px;color:var(--nm-text-3);">image</span>'
                f'<span style="font-weight:600;font-size:13px;">'
                f"{_html_escape(e.name)}</span>"
                f'<span style="color:var(--nm-text-3);font-size:11px;">'
                f"{size_label}</span></div>"
            )
            confidence_html.set_content(
                '<div style="font-size:13px;color:var(--nm-text-2);">'
                "Image loaded. Click <strong>Process</strong> to extract."
                "</div>"
            )
            _show_loaded()
        except Exception as ex:
            notify_error("Couldn't upload that image. Check the file "
                         "format (.jpg, .png) and try again.", ex)

    def _render_result_html(result: dict) -> str:
        cat = result.get("category", "reference")
        # Strip emoji from CATEGORY_LABELS — keep plain text
        cat_label = config.CATEGORY_LABELS.get(cat, cat)
        # Remove leading non-ASCII glyphs (emoji)
        cat_label_clean = "".join(
            ch for ch in cat_label if ord(ch) < 128
        ).strip() or cat
        summary = result.get("summary") or ""
        key_items = result.get("key_items") or []
        people = result.get("people") or []
        dates = result.get("dates") or []
        out = []
        out.append(
            '<div style="font-size:11px;color:var(--nm-text-3);'
            "text-transform:uppercase;letter-spacing:0.08em;"
            'font-weight:600;">Title</div>'
            '<div style="font-weight:600;margin-bottom:12px;'
            f'color:var(--nm-text);">{_html_escape(summary or "(no summary)")}</div>'
        )
        out.append(
            '<div style="font-size:11px;color:var(--nm-text-3);'
            "text-transform:uppercase;letter-spacing:0.08em;"
            f'font-weight:600;">Category</div>'
            '<div style="margin-bottom:12px;">'
            f'<span class="nm-badge nm-cat--{_cat_class(cat)}" '
            f'style="font-size:10px;text-transform:uppercase;'
            f'letter-spacing:0.06em;">'
            f"{_html_escape(cat_label_clean)}</span></div>"
        )
        if key_items:
            out.append(
                '<div style="font-size:11px;color:var(--nm-text-3);'
                "text-transform:uppercase;letter-spacing:0.08em;"
                'font-weight:600;">Key items</div>'
                '<ul style="margin:4px 0 12px;padding-left:18px;">'
                + "".join(
                    f'<li>{_html_escape(str(it))}</li>' for it in key_items[:10]
                )
                + "</ul>"
            )
        if dates:
            badges = "".join(
                f'<span class="nm-badge nm-badge--info">'
                f'<span class="material-icons" style="font-size:10px;">'
                f"event</span> {_html_escape(str(d))}</span>"
                for d in dates[:6]
            )
            out.append(
                '<div style="font-size:11px;color:var(--nm-text-3);'
                "text-transform:uppercase;letter-spacing:0.08em;"
                'font-weight:600;">Dates extracted</div>'
                '<div style="display:flex;flex-wrap:wrap;gap:6px;'
                f'margin:6px 0 12px;">{badges}</div>'
            )
        if people:
            badges = "".join(
                f'<span class="nm-badge nm-badge--accent">'
                f'<span class="material-icons" style="font-size:10px;">'
                f"person</span> {_html_escape(str(p))}</span>"
                for p in people[:6]
            )
            out.append(
                '<div style="font-size:11px;color:var(--nm-text-3);'
                "text-transform:uppercase;letter-spacing:0.08em;"
                'font-weight:600;">People</div>'
                '<div style="display:flex;flex-wrap:wrap;gap:6px;'
                f'margin-top:6px;">{badges}</div>'
            )
        return "".join(out)

    async def _process():
        if not state["image_path"] or state["busy"]:
            return
        state["busy"] = True
        process_btn.props("loading disable")
        after_body.set_content(
            '<div style="color:var(--nm-text-3);font-size:13px;'
            'display:flex;align-items:center;gap:6px;">'
            '<span class="nm-pulse-dot"></span> Analysing image…'
            "</div>"
        )
        from datetime import datetime as _dt
        t0 = _dt.now()
        try:
            result = await asyncio.to_thread(
                vision_pipeline.extract_from_image,
                state["image_path"],
                _shared.model_generate, _shared._vector_store, None,
                Path(state["image_path"]).stem,
            )
        except Exception as ex:
            after_body.set_content(
                f'<div style="color:#B91C1C;font-size:13px;">'
                f"Vision failed: {_html_escape(str(ex))}</div>"
            )
            state["busy"] = False
            process_btn.props(remove="loading disable")
            return
        elapsed = (_dt.now() - t0).total_seconds()
        state["elapsed_ms"] = int(elapsed * 1000)
        state["busy"] = False
        process_btn.props(remove="loading disable")
        privacy_monitor.increment("local_inference_calls")
        privacy_monitor.increment("images_processed")
        if result.get("error"):
            after_body.set_content(
                f'<div style="color:#B91C1C;font-size:13px;">'
                f"<strong>Error:</strong> {_html_escape(result['error'])}</div>"
            )
            return
        state["result"] = result
        confidence = result.get("confidence")
        conf_text = f"{confidence:.2f}" if isinstance(confidence, (int, float)) else "—"
        confidence_html.set_content(
            '<div style="font-size:13px;color:var(--nm-text-2);">'
            f"Confidence: <strong>{conf_text}</strong>  ·  Review the output, "
            "then save to ChromaDB or discard.</div>"
        )
        after_time_html.set_content(
            '<span style="font-size:11px;color:var(--nm-text-3);">'
            f"{elapsed:.1f} s</span>"
        )
        after_body.set_content(_render_result_html(result))
        save_btn.classes(remove="nm-hidden")

    def _save_note():
        # vision_pipeline.extract_from_image already added the note to the
        # vector store when it ran. Treat Save as confirmation + reset to
        # empty state so the user can drop another.
        if not state["result"]:
            ui.notify("Process the image first", position="bottom")
            return
        ui.notify("Saved to ChromaDB", position="bottom")
        _discard()

    # Initial state: empty
    _show_empty()


# ── Tab: Import .txt files ───────────────────────────────────────────────────
