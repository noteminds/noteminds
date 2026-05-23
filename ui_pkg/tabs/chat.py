"""
Tab: chat. Extracted from app.py.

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
import user_memory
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




_CHAT_HISTORY_FILE = Path(config.CHAT_HISTORY_FILE)

WELCOME_TEXT = (
    "Hi, I'm Mnemo — your local AI assistant. Here's what I can do:\n\n"
    "- **Manage tasks**: create, list, mark done. Try: \"Create a task: review PR, high priority\".\n"
    "- **Schedule**: add events, show upcoming. Try: \"Add event: lunch Friday 1 pm\".\n"
    "- **Search notes**: semantic recall across everything you've captured.\n"
    "- **Summarize topics**: pull facts from multiple notes into one answer.\n"
    "- **Quiz mode**: drill yourself on study notes (active recall).\n\n"
    "Everything runs locally on your GPU. Nothing leaves the machine."
)

def _welcome_meta() -> str:
    try:
        m = config.get_active_model()
        return f"model: {m['display_name']}  ·  ~{m.get('vram_gb_min', 4)} GB VRAM  ·  runs on your GPU"
    except Exception:
        return "runs on your GPU"

WELCOME_META = _welcome_meta()


def _load_chat_history() -> list:
    if _CHAT_HISTORY_FILE.exists():
        try:
            return json.loads(_CHAT_HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def _save_chat_history(history: list):
    try:
        _CHAT_HISTORY_FILE.write_text(
            json.dumps(history[-40:], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def _wipe_chat_history():
    try:
        _CHAT_HISTORY_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def build_chat_tab():
    """Mnemo chat — pixel-port of design_handoff_noteminds_v1/prototype/tabs/chat.jsx.

    Bubble structure mirrors chat.jsx with the prototype's inline styles verbatim.
    Live data lands in slot-bearing NiceGUI widgets (ui.markdown for streaming
    tokens, ui.textarea for the composer). Everything else is ui.html."""
    chat_state = {"has_user_msg": False, "last_user_msg": None}

    # ── Slash commands ────────────────────────────────────────────────────────
    # Each command maps to a tool in _agent.registry. The first non-whitespace
    # token after the command is the "main string field" (title/topic/query/...).
    SLASH_COMMANDS = [
        {"cmd": "/prep",     "tool": "prepare_for_event", "arg": "topic",
         "hint": "Plan tasks for an upcoming event",
         "example": "/prep Lisbon trip"},
        {"cmd": "/task",     "tool": "create_task",       "arg": "title",
         "hint": "Create a task",
         "example": "/task Buy passport photos"},
        {"cmd": "/event",    "tool": "create_event",      "arg": "title",
         "hint": "Create a calendar event (free-form date in description)",
         "example": "/event Dentist appointment June 28 10:30"},
        {"cmd": "/find",     "tool": "search_notes",      "arg": "query",
         "hint": "Search notes",
         "example": "/find Lisbon"},
        {"cmd": "/summary",  "tool": "summarize_topic",   "arg": "topic",
         "hint": "Summarize notes on a topic",
         "example": "/summary cell division"},
        {"cmd": "/quiz",     "tool": "start_quiz",        "arg": "topic",
         "hint": "Quiz me on a topic",
         "example": "/quiz Python decorators"},
        {"cmd": "/note",     "tool": "organize_note",     "arg": "raw_text",
         "hint": "Organize a raw note",
         "example": "/note Met John at 3pm, owes me $50"},
        {"cmd": "/contacts", "tool": "extract_contacts",  "arg": "text",
         "hint": "Extract contacts from text",
         "example": "/contacts Call Anna 555-0147 anna@x.com"},
        {"cmd": "/tasks",    "tool": "list_tasks",        "arg": None,
         "hint": "List your tasks",
         "example": "/tasks"},
        {"cmd": "/schedule", "tool": "get_schedule",      "arg": None,
         "hint": "Show upcoming events",
         "example": "/schedule"},
        {"cmd": "/goal",     "tool": "create_goal",       "arg": "title",
         "hint": "Create a goal and auto-link related notes",
         "example": "/goal Become fluent in Spanish"},
        {"cmd": "/goals",    "tool": "list_goals",        "arg": None,
         "hint": "List your active goals",
         "example": "/goals"},
    ]
    slash_state = {"items": []}

    # ── PageHead (prototype's <PageHead title="Mnemo" subtitle="..." actions=…/>) ──
    with ui.element("div").classes("nm-page-head"):
        with ui.element("div").classes("nm-page-head__text"):
            ui.html(
                '<div class="nm-page-head__title">Mnemo</div>'
                f'<div class="nm-page-head__sub">Powered by {_html_escape(config.get_active_model()["display_name"])} '
                'running entirely on your local GPU. No internet, no API key.</div>'
            )
        with ui.element("div").classes("nm-page-head__actions"):
            ui.html(
                '<span class="nm-badge nm-badge--success nm-badge--dot">OFFLINE</span>'
            )
            reset_btn = ui.button("Reset", icon="undo").props("flat color=orange-9")

    audio_player = ui.audio("").classes("w-full hidden")

    # ── Chat card ──
    with ui.element("div").classes("nm-card").style("padding: 0;"):
        # Scrollable bubble stream (prototype: <div ref={scrollRef} style={{padding:18, maxHeight:'58vh', overflowY:'auto', display:'flex', flexDirection:'column', gap:14}}>)
        chat_area = ui.column().style(
            "padding: 18px; max-height: 58vh; overflow-y: auto; gap: 14px; width: 100%;"
        )
        chat_area.props('id="nm-chat-area"')

        # Thinking indicator — prototype: {streaming && <div style={{display:'flex',gap:10,alignItems:'center',paddingLeft:4}}><span className="nm-pulse-dot"/>…</div>}
        thinking = ui.html(
            '<div style="display:flex;gap:10px;align-items:center;padding:0 18px 12px 22px;">'
            '<span class="nm-pulse-dot"></span>'
            '<span style="color:var(--nm-text-3);font-size:12px;">Mnemo is thinking…</span>'
            '</div>'
        )
        thinking.style("display: none;")

        # Suggestion chips row — prototype: {!hasUserMsg && <div style={{borderTop:'1px solid var(--nm-border)',padding:'12px 18px',display:'flex',flexWrap:'wrap',gap:8}}>…<button className="nm-chip">…</button>…</div>}
        suggestion_row = ui.row().style(
            "border-top: 1px solid var(--nm-border); padding: 12px 18px; "
            "display: flex; flex-wrap: wrap; gap: 8px; margin: 0;"
        )
        with suggestion_row:
            for sug in [
                "What's on my schedule today?",
                "Summarise notes about Q3 roadmap",
                "Quiz me on spaced repetition",
                "List my high-priority tasks",
            ]:
                chip = ui.html(f'<button class="nm-chip">{sug}</button>')
                chip.on("click", lambda s=sug: _send_with(s))

        # ── Slash-command palette: shown when the textarea starts with "/" ──
        slash_palette = ui.column().style(
            "border-top: 1px solid var(--nm-border); padding: 8px 12px; gap: 2px; "
            "margin: 0; display: none; max-height: 220px; overflow-y: auto; "
            "background: var(--nm-bg-elev);"
        )

        # Composer — prototype: <div style={{borderTop:'1px solid var(--nm-border)',padding:12,display:'flex',gap:8,alignItems:'flex-end'}}><button className="nm-btn"…><Icon mic/></button><textarea className="nm-textarea"…/><Button variant="primary" icon="send">Send</Button></div>
        with ui.row().style(
            "border-top: 1px solid var(--nm-border); padding: 12px; "
            "display: flex; gap: 8px; align-items: flex-end; margin: 0; width: 100%;"
        ):
            ui.html(
                '<button class="nm-btn" id="nm-chat-mic" title="Voice command" '
                'style="padding:8px 10px;">'
                '<span class="material-icons" style="font-size:18px;">mic</span>'
                '</button>'
            )
            input_field = (
                ui.textarea(placeholder="Ask Mnemo anything about your notes…")
                .props("outlined dense autogrow")
                .classes("flex-1")
                .style("min-height: 44px;")
            )
            send_btn = ui.button("Send", icon="send").props("color=orange-9")
            send_btn.bind_enabled_from(
                input_field, "value",
                backward=lambda v: bool(v and v.strip()),
            )

    # ── Helpers ──
    def _scroll_chat():
        # Re-enter the chat_area slot so this works from background tasks too
        # (asyncio.create_task spawns a task with an empty slot stack, which
        # makes the bare ui.run_javascript call fail to find its client).
        #
        # Swallow RuntimeError for dead clients: if the user closed the tab
        # mid-response, chat_area's slot/client may already be gone. That's
        # an expected UX flow, not a real error — there's nothing to scroll.
        try:
            with chat_area:
                ui.run_javascript(
                    'const el = document.getElementById("nm-chat-area");'
                    ' if (el) el.scrollTop = el.scrollHeight;'
                )
        except RuntimeError:
            # Client/slot was deleted while we were generating; ignore.
            return

    def _set_thinking(on: bool):
        thinking.style(f"display: {'flex' if on else 'none'};")

    def _hide_suggestions():
        if not chat_state["has_user_msg"]:
            chat_state["has_user_msg"] = True
            suggestion_row.style("display: none;")

    # Per-instance TTS streaming state. The producer thread pushes wav paths
    # into `queue` as Kokoro emits them; the audio element advances through
    # them via its `ended` event. `gen_id` lets a new speak() invalidate any
    # in-flight chain from a prior message so we don't accidentally interleave.
    _tts_state = {
        "queue": collections.deque(),
        "gen_id": 0,
        "playing": False,
    }

    def _tts_advance():
        """Called when the current chunk finishes — load the next one if any."""
        if not _tts_state["queue"]:
            _tts_state["playing"] = False
            return
        nxt = _tts_state["queue"].popleft()
        audio_player.set_source(nxt)
        audio_player.props("autoplay")

    audio_player.on("ended", lambda e: _tts_advance())

    async def _speak_text(text: str):
        if not text or not text.strip():
            return
        # Invalidate any prior in-flight stream and clear pending chunks.
        _tts_state["gen_id"] += 1
        my_gen = _tts_state["gen_id"]
        _tts_state["queue"].clear()
        _tts_state["playing"] = False

        loop = asyncio.get_event_loop()
        first_event = asyncio.Event()

        def _producer():
            """Pull wav paths off Kokoro and feed them into the shared queue.
            Runs in a worker thread (Kokoro is sync + CPU-bound)."""
            try:
                first_seen = False
                for path in voice_manager.speak_streaming(
                    text, voice_manager.DEFAULT_VOICE, 0.95, 4000,
                ):
                    # Cancelled by a newer speak() call — stop synthesizing.
                    if my_gen != _tts_state["gen_id"]:
                        return
                    if not first_seen:
                        first_seen = True
                        _tts_state["queue"].append(path)
                        loop.call_soon_threadsafe(first_event.set)
                    else:
                        _tts_state["queue"].append(path)
            except Exception as ex:
                loop.call_soon_threadsafe(
                    lambda e=ex: notify_error(
                        "Voice playback failed — check your audio output.",
                        e,
                    )
                )
                loop.call_soon_threadsafe(first_event.set)

        # Kick off synthesis in the background and wait only for the first
        # chunk — playback can start while later chunks are still rendering.
        asyncio.create_task(asyncio.to_thread(_producer))
        try:
            await asyncio.wait_for(first_event.wait(), timeout=15.0)
        except asyncio.TimeoutError:
            return
        if my_gen != _tts_state["gen_id"]:
            return
        if not _tts_state["queue"]:
            return

        first = _tts_state["queue"].popleft()
        audio_player.set_source(first)
        audio_player.classes(remove="hidden")
        audio_player.props("autoplay")
        _tts_state["playing"] = True
        privacy_monitor.increment("tts_calls")

    # ── Bubble renderers — port of ChatMessage in chat.jsx, inline styles verbatim ──
    def _render_user_bubble(text: str, ts: Optional[str] = None):
        import html as _html
        ts = ts or _now_hm()
        escaped = _html.escape(text).replace("\n", "<br>")
        with chat_area:
            user_html = ui.html(
                '<div style="display:flex;justify-content:flex-end;gap:10px;'
                'width:100%;">'
                '<div style="max-width:72%;display:flex;flex-direction:column;'
                'gap:4px;min-width:0;">'
                '<div style="display:flex;align-items:baseline;gap:8px;font-size:11px;'
                'color:var(--nm-text-3);justify-content:flex-end;">'
                f'<span style="font-weight:600;">You</span><span>·</span><span>{ts}</span>'
                '</div>'
                '<div style="padding:10px 14px;border-radius:12px;'
                'background:var(--nm-accent);color:white;border:none;'
                'font-size:13.5px;line-height:1.55;white-space:pre-wrap;'
                'word-wrap:break-word;">'
                f'{escaped}'
                '</div>'
                '</div></div>'
            )
            user_html.style("width:100%;display:block;")

    def _render_assistant_bubble(text: str = "…",
                                 ts: Optional[str] = None,
                                 meta: Optional[str] = None,
                                 with_actions: bool = True):
        """Returns the inner ui.markdown widget for live-streaming updates.
        DOM mirrors ChatMessage in chat.jsx: Mark avatar (28 px) +
        column(meta-row, bubble, optional actions)."""
        ts = ts or _now_hm()
        with chat_area:
            with ui.row().classes("no-wrap").style(
                "display:flex;justify-content:flex-start;gap:10px;margin:0;"
                "width:100%;"
            ):
                ui.html(
                    '<div style="width:28px;height:28px;background:var(--nm-accent);'
                    'border-radius:7px;display:grid;place-items:center;flex-shrink:0;">'
                    + _avatar_inner_svg(18) + '</div>'
                )
                with ui.column().classes("nm-bubble-col").style(
                    "flex:0 1 auto;max-width:65%;"
                    "display:flex;flex-direction:column;gap:4px;"
                    "min-width:0;margin:0;padding:0;"
                ):
                    ui.html(
                        '<div style="display:flex;align-items:baseline;gap:8px;'
                        'font-size:11px;color:var(--nm-text-3);">'
                        f'<span style="font-weight:600;">Mnemo</span>'
                        f'<span>·</span><span>{ts}</span></div>'
                    )
                    with ui.element("div").classes("nm-bubble").style(
                        "padding:12px 16px;border-radius:12px;"
                        "background:var(--nm-bg-elev);color:var(--nm-text);"
                        "border:1px solid var(--nm-border);"
                        "box-shadow:var(--nm-shadow-sm);"
                        "font-size:13.5px;line-height:1.55;"
                        "word-wrap:break-word;"
                    ):
                        md = ui.markdown(text)
                        if meta:
                            ui.html(
                                '<div style="margin-top:10px;padding-top:10px;'
                                'border-top:1px dashed var(--nm-border);'
                                'font-size:11px;color:var(--nm-text-3);'
                                'font-family:\'JetBrains Mono\',ui-monospace,'
                                'SFMono-Regular,Menlo,monospace;">'
                                f'{meta}</div>'
                            )
                    if with_actions:
                        with ui.row().style(
                            "display:flex;gap:4px;margin:2px 0 0 0;"
                        ):
                            ui.button(
                                icon="content_copy",
                                on_click=lambda m=md: (
                                    ui.run_javascript(
                                        'navigator.clipboard.writeText('
                                        + json.dumps(m.content) + ')'
                                    ),
                                    ui.notify("Copied", position="bottom"),
                                ),
                            ).props("flat dense round size=sm").tooltip("Copy")
                            ui.button(
                                icon="volume_up",
                                on_click=lambda m=md: _speak_text(m.content),
                            ).props("flat dense round size=sm").tooltip("Speak")
                            ui.button(
                                icon="refresh",
                                on_click=lambda: _regenerate_last(),
                            ).props("flat dense round size=sm").tooltip("Regenerate")
        return md

    # ── Welcome + replay history ──
    _render_assistant_bubble(WELCOME_TEXT, meta=WELCOME_META, with_actions=False)
    saved = _load_chat_history()
    for turn in saved:
        role = turn.get("role")
        content = turn.get("content", "")
        if role == "user":
            _render_user_bubble(content)
            chat_state["has_user_msg"] = True
        elif role == "assistant":
            _render_assistant_bubble(content)
    if chat_state["has_user_msg"]:
        suggestion_row.style("display: none;")

    # ── Slash-command palette plumbing ──
    def _hide_palette():
        slash_palette.style("display: none;")

    def _show_palette():
        slash_palette.style(
            "border-top: 1px solid var(--nm-border); padding: 8px 12px; gap: 2px; "
            "margin: 0; display: flex; flex-direction: column; max-height: 220px; "
            "overflow-y: auto; background: var(--nm-bg-elev);"
        )

    def _render_palette(prefix: str):
        slash_palette.clear()
        prefix = (prefix or "").lower().strip()
        matches = [c for c in SLASH_COMMANDS if c["cmd"].startswith(prefix)]
        if not matches:
            _hide_palette()
            return
        slash_state["items"] = matches
        with slash_palette:
            for c in matches:
                cmd = c["cmd"]
                hint = c["hint"]
                example = c["example"]
                row_html = (
                    '<div class="nm-slash-item" '
                    'style="display:flex;justify-content:space-between;align-items:baseline;'
                    'padding:6px 8px;border-radius:8px;cursor:pointer;gap:12px;">'
                    '<div style="display:flex;flex-direction:column;min-width:0;">'
                    f'<span style="font-family:\'JetBrains Mono\',ui-monospace,monospace;'
                    f'font-size:13px;font-weight:600;color:var(--nm-accent);">{cmd}</span>'
                    f'<span style="font-size:11.5px;color:var(--nm-text-3);">{hint}</span>'
                    '</div>'
                    f'<span style="font-family:\'JetBrains Mono\',ui-monospace,monospace;'
                    f'font-size:11px;color:var(--nm-text-3);white-space:nowrap;">{example}</span>'
                    '</div>'
                )
                item = ui.html(row_html)
                item.on("click", lambda _e=None, cc=c: _accept_slash(cc))
        _show_palette()

    def _accept_slash(cmd_entry: dict):
        # Insert "/cmd " into the textarea; if the command takes no argument,
        # send immediately.
        if cmd_entry.get("arg") is None:
            _hide_palette()
            asyncio.create_task(_send(cmd_entry["cmd"]))
            return
        input_field.value = cmd_entry["cmd"] + " "
        _hide_palette()
        ui.run_javascript(
            'const ta = document.querySelector("textarea");'
            ' if (ta) { ta.focus(); '
            ' ta.selectionStart = ta.selectionEnd = ta.value.length; }'
        )

    def _on_input_change(_e=None):
        val = (input_field.value or "")
        if val.startswith("/") and "\n" not in val and " " not in val:
            _render_palette(val)
        else:
            _hide_palette()

    def _dispatch_slash(msg: str) -> Optional[str]:
        """If `msg` is a /command, execute the matching tool directly and
        return its output. Returns None for non-slash messages."""
        if not msg.startswith("/"):
            return None
        head, _, tail = msg.partition(" ")
        head = head.lower().strip()
        tail = tail.strip()
        entry = next((c for c in SLASH_COMMANDS if c["cmd"] == head), None)
        if entry is None:
            return f"Unknown command `{head}`. Type `/` to see available commands."
        tool_name = entry["tool"]
        arg_field = entry["arg"]
        registry = getattr(_shared._agent, "registry", {}) or {}
        fn = registry.get(tool_name)
        if fn is None:
            return f"Tool `{tool_name}` is not available."
        try:
            if arg_field is None:
                return str(fn())
            if not tail:
                return (
                    f"`{head}` needs an argument. Example: `{entry['example']}`"
                )
            return str(fn(**{arg_field: tail}))
        except Exception as e:
            return f"Command `{head}` failed: {e}"

    # ── Send flow ──
    async def _send(text: Optional[str] = None):
        msg = (text if text is not None else input_field.value or "").strip()
        if not msg:
            return
        input_field.value = ""
        _hide_palette()
        chat_state["last_user_msg"] = msg
        _hide_suggestions()
        _render_user_bubble(msg)
        _scroll_chat()

        # Slash-commands bypass the LLM entirely — direct tool dispatch.
        if msg.startswith("/"):
            _set_thinking(True)
            _scroll_chat()
            result = await asyncio.to_thread(_dispatch_slash, msg)
            _set_thinking(False)
            _render_assistant_bubble(result or "Done.", with_actions=True)
            _scroll_chat()
            try:
                privacy_monitor.increment("local_inference_calls")
            except Exception:
                pass
            hist = _load_chat_history()
            hist.append({"role": "user", "content": msg})
            hist.append({"role": "assistant", "content": result or "Done."})
            _save_chat_history(hist)
            return

        bot_md = _render_assistant_bubble("", with_actions=True)
        _set_thinking(True)
        _scroll_chat()

        _SENTINEL = object()

        def _safe_next(g):
            try:
                return next(g)
            except StopIteration:
                return _SENTINEL

        loop = asyncio.get_event_loop()
        accumulated = ""
        response_final = ""
        scroll_throttle = {"count": 0}
        try:
            gen = _shared._agent.chat_stream(msg)
            while True:
                chunk = await loop.run_in_executor(None, _safe_next, gen)
                if chunk is _SENTINEL:
                    break
                if not accumulated:
                    _set_thinking(False)
                accumulated += chunk
                bot_md.content = accumulated
                scroll_throttle["count"] += 1
                if scroll_throttle["count"] % 4 == 0:
                    _scroll_chat()
            response_final = accumulated
            _set_thinking(False)
            _scroll_chat()
            privacy_monitor.increment("local_inference_calls")
            hist = _load_chat_history()
            hist.append({"role": "user", "content": msg})
            hist.append({"role": "assistant", "content": response_final})
            _save_chat_history(hist)
            # Fire-and-forget: extract durable facts from the user's turn so
            # future messages can be personalized. Runs in a worker thread so
            # it never blocks the chat UI.
            if _shared._user_facts is not None and user_memory.looks_self_referential(msg):
                def _do_extract(message=msg):
                    try:
                        user_memory.extract_and_store(
                            message, _shared.model_generate,
                            _shared._user_facts, source="chat",
                        )
                    except Exception:
                        pass
                asyncio.get_event_loop().run_in_executor(None, _do_extract)
        except Exception as e:
            _set_thinking(False)
            bot_md.content = f"Error: {e}"
            _scroll_chat()

    async def _send_with(text: str):
        await _send(text)

    async def _regenerate_last():
        last = chat_state.get("last_user_msg")
        if not last:
            ui.notify("Nothing to regenerate yet.", position="bottom")
            return
        await _send(last)

    async def _send_from_input():
        await _send()

    send_btn.on("click", _send_from_input)
    input_field.on("keydown.enter", _send_from_input)
    input_field.on("keydown.shift.enter.prevent", lambda: None)
    input_field.on("update:model-value", _on_input_change)
    input_field.on("keydown.escape", lambda: _hide_palette())

    # ── Reset confirm modal ──
    with ui.dialog() as reset_dialog, ui.card().classes("p-6 max-w-md").style(
        "border-radius: 18px;"
    ):
        ui.html(
            '<div style="font-size:16px;font-weight:600;color:var(--nm-text);'
            'margin-bottom:6px;">Reset conversation?</div>'
            '<div style="color:var(--nm-text-3);font-size:13px;margin-bottom:20px;">'
            'This clears the chat in the UI. Your notes, tasks, and schedule remain '
            'untouched.</div>'
        )
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=reset_dialog.close).props("flat")
            ui.button("Reset", icon="undo",
                      on_click=lambda: (_reset_full(), reset_dialog.close())) \
                .props("color=orange-9")

    def _reset_full():
        _shared._agent.reset()
        _wipe_chat_history()
        chat_area.clear()
        chat_state["has_user_msg"] = False
        chat_state["last_user_msg"] = None
        suggestion_row.style(
            "border-top: 1px solid var(--nm-border); padding: 12px 18px; "
            "display: flex; flex-wrap: wrap; gap: 8px; margin: 0;"
        )
        _render_assistant_bubble(
            "Conversation cleared. What would you like to do next?",
            meta=WELCOME_META, with_actions=False,
        )
        ui.notify("Conversation cleared", position="bottom")

    reset_btn.on("click", reset_dialog.open)

    # ── Mic: MediaRecorder → /_nm/voice_command → input field. Inline-style
    #    accent recolor on the same #nm-chat-mic button when recording. ──
    ui.add_body_html("""
    <script>
    (function() {
        if (window.__nmChatMicWired) return;
        window.__nmChatMicWired = true;
        let rec = null, chunks = [], stream = null;
        const paintRecording = (on) => {
            const b = document.getElementById('nm-chat-mic');
            if (!b) return;
            if (on) { b.style.background = 'var(--nm-accent)'; b.style.color = 'white'; }
            else    { b.style.background = ''; b.style.color = ''; }
        };
        document.addEventListener('click', async (ev) => {
            const target = ev.target.closest && ev.target.closest('#nm-chat-mic');
            if (!target) return;
            ev.preventDefault();
            if (rec && rec.state === 'recording') { rec.stop(); return; }
            try {
                stream = await navigator.mediaDevices.getUserMedia({audio: true});
                chunks = [];
                rec = new MediaRecorder(stream, {mimeType: 'audio/webm'});
                rec.ondataavailable = e => chunks.push(e.data);
                rec.onstop = async () => {
                    paintRecording(false);
                    if (stream) stream.getTracks().forEach(t => t.stop());
                    const blob = new Blob(chunks, {type: 'audio/webm'});
                    const fd = new FormData();
                    fd.append('audio', blob, 'rec.webm');
                    const r = await fetch('/_nm/voice_command', {method:'POST', body: fd});
                    const j = await r.json();
                    if (j.ok && j.transcript) {
                        const ta = document.querySelector('#nm-chat-area')
                            ?.parentElement?.querySelector('textarea');
                        if (ta) {
                            ta.value = j.transcript;
                            ta.dispatchEvent(new Event('input', {bubbles: true}));
                            ta.focus();
                        }
                    }
                };
                rec.start();
                paintRecording(true);
            } catch (e) {
                paintRecording(false);
                console.error('Mic error:', e);
            }
        });
    })();
    </script>
    """)


# ── Tab: Add Text Note ───────────────────────────────────────────────────────
