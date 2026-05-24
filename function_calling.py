"""
Nine tools for Gemma 4 function calling:
  create_task, search_notes, organize_note, extract_contacts,
  summarize_topic, create_event, get_schedule, list_tasks, start_quiz

TOOL_SCHEMAS — passed to processor.apply_chat_template(tools=...)
FUNCTION_REGISTRY — Python callables keyed by tool name
"""
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

import config
import license_client
from repositories import GoalsRepository
from schemas import Note


def _demo_gate(fn, label: str):
    """Wrap a mutating tool so it refuses in demo mode.

    The refusal string is returned to the model so the assistant can tell the
    user why nothing happened. License is checked per-call, not at registry
    build time, so activation takes effect immediately.
    """
    def wrapper(**kwargs):
        if not license_client.status().is_active:
            return (
                f"[Demo mode] {label} is disabled. "
                "Tell the user they need to activate a NoteMinds license "
                "(Settings → Account) before this action will work."
            )
        return fn(**kwargs)
    wrapper.__name__ = getattr(fn, "__name__", "demo_gated") + "_gated"
    return wrapper


def _trigger_graph_rebuild() -> None:
    """Best-effort: ask the Graph tab to redraw after a vector-store mutation.
    Silent no-op until the Graph tab has been built (hook is None)."""
    try:
        from ui_pkg import state as _shared
        hook = getattr(_shared, "_GRAPH_REBUILD_HOOK", None)
        if callable(hook):
            hook()
    except Exception:
        pass


def _trigger_graph_rerender() -> None:
    """Lighter sibling: just re-read graph.json and redraw. Used when the
    caller has already patched the cache via graph.add_note_to_graph and a
    full rebuild would be wasted work. Falls back to rebuild if rerender
    isn't wired up."""
    try:
        from ui_pkg import state as _shared
        hook = (getattr(_shared, "_GRAPH_RERENDER_HOOK", None)
                or getattr(_shared, "_GRAPH_REBUILD_HOOK", None))
        if callable(hook):
            hook()
    except Exception:
        pass


def _after_note_added(node_id: str, vector_store) -> None:
    """Incrementally patch graph.json for a freshly-added note, then ask the
    Graph tab to redraw. Used by tool handlers that bypass note_pipeline (and
    therefore its built-in incremental hook) by calling vector_store.add_note
    directly."""
    try:
        import graph as _graph_mod
        _graph_mod.add_note_to_graph(node_id, vector_store)
    except Exception:
        pass
    _trigger_graph_rerender()

# ── Tool schemas (OpenAI-compatible format accepted by Gemma 4 chat template) ──

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "create_task",
            "description": (
                "Create a new actionable task from a note and add it to the task list. "
                "Use this when the user wants to track something they need to do."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Short, clear task title (max 80 chars)",
                    },
                    "description": {
                        "type": "string",
                        "description": "Full task description with context",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["high", "medium", "low"],
                        "description": "Task priority level",
                    },
                    "due_date": {
                        "type": "string",
                        "description": "Due date in YYYY-MM-DD format, or null if not specified",
                    },
                    "category": {
                        "type": "string",
                        "description": "Task category (e.g. work, personal, health)",
                    },
                },
                "required": ["title", "priority"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_notes",
            "description": (
                "Search the notes knowledge base using semantic similarity. "
                "Use this to find notes relevant to a topic or question."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language search query",
                    },
                    "n_results": {
                        "type": "integer",
                        "description": "Number of results to return (default 5)",
                    },
                    "category_filter": {
                        "type": "string",
                        "description": "Optional: filter by note category",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "organize_note",
            "description": (
                "Re-structure and clean up a raw note, classifying it into the right category "
                "and extracting key information."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "raw_text": {
                        "type": "string",
                        "description": "The raw, unstructured note text to organize",
                    },
                    "target_category": {
                        "type": "string",
                        "description": "Optional: force a specific category",
                    },
                },
                "required": ["raw_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "extract_contacts",
            "description": (
                "Extract people and their contact information from a note. "
                "Returns a list of contacts with name, phone, email, and context."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "Text to extract contacts from",
                    },
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "summarize_topic",
            "description": (
                "Search all notes on a topic and produce a concise summary. "
                "Use this for questions like 'what do I know about X?' or 'summarize my notes on Y'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "The topic to summarize",
                    },
                    "max_notes": {
                        "type": "integer",
                        "description": "Max number of notes to include (default 10)",
                    },
                },
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_event",
            "description": (
                "Create a calendar event with a specific date and time. "
                "Use when the user mentions a concrete date/time for something "
                "(meeting, appointment, deadline, reminder)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Event title",
                    },
                    "date": {
                        "type": "string",
                        "description": "Date in YYYY-MM-DD format",
                    },
                    "time": {
                        "type": "string",
                        "description": "Time in HH:MM format (24h), e.g. '14:00'. Use '00:00' if no time given.",
                    },
                    "location": {
                        "type": "string",
                        "description": "Optional location or meeting link",
                    },
                    "description": {
                        "type": "string",
                        "description": "Additional details about the event",
                    },
                },
                "required": ["title", "date", "time"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_quiz",
            "description": (
                "Generate a quiz from the user's study notes on a topic. "
                "Use when the user asks to be tested, quizzed, or drilled on something."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "Topic to quiz the user on (searches education notes)",
                    },
                    "n_questions": {
                        "type": "integer",
                        "description": "Number of questions to generate (default 5, max 10)",
                    },
                    "difficulty": {
                        "type": "string",
                        "enum": ["easy", "medium", "hard"],
                        "description": "Quiz difficulty level",
                    },
                },
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_schedule",
            "description": (
                "Show upcoming calendar events. Use when the user asks about "
                "their schedule, what's coming up, or events on a specific date."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {
                        "type": "integer",
                        "description": "How many days ahead to look (default 7)",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "prepare_for_event",
            "description": (
                "When the user asks what they need to do BEFORE a trip, deadline, "
                "or event, scan their notes about that topic, extract every concrete "
                "blocker/action item, and automatically create tasks for each. "
                "Use for queries like 'what do I need to do before my Lisbon trip', "
                "'help me prep for the exam', 'what's blocking my move', "
                "'что мне нужно сделать перед поездкой в X'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "The trip/event/deadline the user is preparing for (e.g. 'Lisbon trip', 'orgo midterm', 'Emma's graduation party')",
                    },
                    "deadline": {
                        "type": "string",
                        "description": "Optional event date in YYYY-MM-DD format",
                    },
                },
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_goal",
            "description": (
                "Create a long-term goal that anchors a cluster of related "
                "notes on the knowledge graph. Use when the user says they "
                "want to commit to something ongoing: 'I want to become "
                "fluent in Spanish', 'My goal is to ship the side project', "
                "'хочу к концу года выучить...'. Goals appear on the graph "
                "as oversized star nodes. The system semantically auto-links "
                "the most relevant existing notes; the user can fine-tune in "
                "the Graph tab."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Short goal title (max 200 chars)",
                    },
                    "description": {
                        "type": "string",
                        "description": "Why this goal matters and what 'done' looks like",
                    },
                    "auto_link_threshold": {
                        "type": "number",
                        "description": (
                            "Cosine similarity cutoff for auto-linking notes "
                            "(0.0–1.0). Default 0.45; raise for stricter matches, "
                            "lower for broader coverage."
                        ),
                    },
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_goals",
            "description": (
                "Show the user's current goals with linked-note counts. Use "
                "when they ask 'what goals do I have', 'show my goals', "
                "'какие у меня цели'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["active", "completed", "archived", "all"],
                        "description": "Which goals to show (default active)",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_tasks",
            "description": (
                "List the user's tasks from tasks.json. Use when the user asks "
                '"what tasks do I have", "show my todo", "какие у меня дела". '
                "Filter by priority or due date."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filter": {
                        "type": "string",
                        "enum": ["all", "today", "overdue", "pending", "done"],
                        "description": "Which tasks to show (default: pending)",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["any", "high", "medium", "low"],
                        "description": "Filter by priority level",
                    },
                },
                "required": [],
            },
        },
    },
]


# ── Python implementations ─────────────────────────────────────────────────────

def _load_tasks() -> list:
    path = Path(config.TASKS_FILE)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def _save_tasks(tasks: list):
    config.atomic_write_text(
        config.TASKS_FILE,
        json.dumps(tasks, ensure_ascii=False, indent=2),
    )


def _load_contacts() -> list:
    path = Path(config.CONTACTS_FILE)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def _save_contacts(contacts: list):
    config.atomic_write_text(
        config.CONTACTS_FILE,
        json.dumps(contacts, ensure_ascii=False, indent=2),
    )


def create_task(
    title: str,
    priority: str = "medium",
    description: str = "",
    due_date: Optional[str] = None,
    category: str = "",
    _vector_store=None,
) -> str:
    task = {
        "id": str(uuid.uuid4())[:8],
        "title": title,
        "description": description,
        "priority": priority,
        "due_date": due_date,
        "category": category or "",  # don't hardcode "general"; UI hides empty
        "created_at": datetime.now().isoformat(),
        "done": False,
        "status": "pending",
    }
    tasks = _load_tasks()
    tasks.append(task)
    _save_tasks(tasks)

    if _vector_store:
        mirror_text = f"TASK: {title}. {description}"
        mirror = Note(
            id=f"task_{task['id']}",
            title=title[:80] or "Task",
            raw=mirror_text,
            structured=mirror_text,
            category="todo",
            category_source="user",
            priority=priority if priority in config.PRIORITY_LEVELS else "medium",
            summary=description[:200] or title[:200],
            source="create_task",
        )
        _vector_store.add_note(
            note_id=mirror.id,
            text=mirror.document_text(),
            metadata=mirror.to_chroma_metadata(),
        )
        _after_note_added(mirror.id, _vector_store)

    return (
        f"Task created: '{title}' [{priority} priority]"
        + (f", due {due_date}" if due_date else "")
    )


def search_notes(
    query: str,
    n_results: int = 5,
    category_filter: Optional[str] = None,
    _vector_store=None,
    _model_generate=None,
) -> str:
    if _vector_store is None:
        return "Search unavailable: vector store not initialised."

    # Cast a wider net then rerank — Chroma's cosine pass is recall-biased and
    # mixes in plenty of weakly-relevant hits. The reranker reads each note
    # and re-orders by actual query relevance.
    import rerank as _rerank
    fetch_n = max(n_results, min(20, n_results * 4))
    results = _vector_store.search(
        query, n_results=fetch_n, category_filter=category_filter,
    )
    cands = _rerank.candidates_from_chroma(results)
    if not cands:
        return "No relevant notes found."
    ranked = _rerank.rerank_notes(
        query, cands, model_generate=_model_generate, top_k=n_results,
    )
    docs = [c.get("text", "") for c in ranked]
    metas = [c.get("metadata") or {} for c in ranked]

    def _sanitize(text: str) -> str:
        # Notes may contain raw markdown ('# Heading', '**bold**', backticks)
        # that, when echoed through the chat markdown renderer, turns into
        # huge headers and inconsistent typography mid-result list. Strip the
        # active markdown markers but keep the prose intact.
        import re as _re
        text = _re.sub(r"^\s*#{1,6}\s*", "", text, flags=_re.MULTILINE)
        text = _re.sub(r"\*{1,3}", "", text)
        text = _re.sub(r"`+", "", text)
        text = _re.sub(r"\s+", " ", text).strip()
        return text

    lines = [f"Found {len(docs)} note(s) matching '{query}':\n"]
    for i, (doc, meta) in enumerate(zip(docs, metas), 1):
        cat = meta.get("category", "?")
        src_title = meta.get("source_title", "")
        src_file  = meta.get("source_file", "")
        cit_parts = []
        if src_title:
            cit_parts.append(f'"{src_title}"')
        if src_file:
            cit_parts.append(src_file)
        citation = f" [ref: {' · '.join(cit_parts)}]" if cit_parts else ""
        body = _sanitize(doc)[:200]
        lines.append(f"{i}. [{cat}]{citation} {body}")
    return "\n".join(lines)


def organize_note(
    raw_text: str,
    target_category: Optional[str] = None,
    _note_pipeline=None,
    _vector_store=None,
) -> str:
    if _note_pipeline is None:
        return f"Note saved (pipeline not available): {raw_text[:100]}..."

    result = _note_pipeline.process_note(raw_text, source="organize_note")
    if target_category:
        result["category"] = target_category
        result["category_source"] = "user"

    if _vector_store:
        # Reuse the model from the pipeline result; process_note returned a
        # Note.model_dump(mode="json") so re-validation parses ISO timestamps.
        note = Note.model_validate({**result, "id": str(uuid.uuid4())[:8],
                                    "source": "organize"})
        _vector_store.add_note(
            note_id=note.id,
            text=note.document_text(),
            metadata=note.to_chroma_metadata(),
        )
        _after_note_added(note.id, _vector_store)

    return (
        f"Note organized as [{result.get('category', '?')}]: "
        f"{result.get('summary', raw_text[:100])}"
    )


def extract_contacts(text: str, _vector_store=None) -> str:
    import re

    # Simple regex extraction as fallback (model does the heavy lifting in agent)
    phone_pattern = r"\b(\+?\d[\d\s\-\(\)]{6,}\d)\b"
    email_pattern = r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"

    phones = re.findall(phone_pattern, text)
    emails = re.findall(email_pattern, text)

    name_pattern = r"(?:call|contact|email|meet|see|spoke with|from)\s+([A-Z][a-z]+ [A-Z][a-z]+)"
    names = re.findall(name_pattern, text)

    if not names and not phones and not emails:
        return "No clear contact information found in the text."

    saved = _load_contacts()
    for name in names or ["Unknown"]:
        contact = {
            "id": str(uuid.uuid4())[:8],
            "name": name,
            "phones": phones,
            "emails": emails,
            "context": text[:200],
            "created_at": datetime.now().isoformat(),
        }
        saved.append(contact)

        if _vector_store:
            contact_text = (
                f"CONTACT: {name}. Phone: {', '.join(phones)}. "
                f"Email: {', '.join(emails)}."
            )
            mirror = Note(
                id=f"contact_{contact['id']}",
                title=f"Contact: {name}"[:80],
                raw=contact_text,
                structured=contact_text,
                category="contact",
                category_source="llm",
                summary=f"Contact: {name}",
                people=[name] if name and name != "Unknown" else [],
                source="extract_contacts",
            )
            _vector_store.add_note(
                note_id=mirror.id,
                text=mirror.document_text(),
                metadata=mirror.to_chroma_metadata(),
            )
            _after_note_added(mirror.id, _vector_store)

    _save_contacts(saved)
    parts = []
    if names:
        parts.append(f"Names: {', '.join(names)}")
    if phones:
        parts.append(f"Phones: {', '.join(phones)}")
    if emails:
        parts.append(f"Emails: {', '.join(emails)}")
    return "Contacts extracted — " + "; ".join(parts)


def summarize_topic(topic: str, max_notes: int = 10, _vector_store=None,
                    _model_generate=None) -> str:
    if _vector_store is None:
        return "Summary unavailable: vector store not initialised."

    import rerank as _rerank
    fetch_n = max(max_notes, min(24, max_notes * 3))
    results = _vector_store.search(topic, n_results=fetch_n)
    cands = _rerank.candidates_from_chroma(results)
    if not cands:
        return f"No notes found about '{topic}'."
    ranked = _rerank.rerank_notes(
        topic, cands, model_generate=_model_generate, top_k=max_notes,
    )
    docs = [c.get("text", "") for c in ranked]
    metas = [c.get("metadata") or {} for c in ranked]

    # Include source citations for each note
    sections = []
    for i, (doc, meta) in enumerate(zip(docs[:max_notes], metas[:max_notes]), 1):
        src_title = meta.get("source_title", "")
        src_file  = meta.get("source_file", "")
        cit_parts = []
        if src_title:
            cit_parts.append(f'"{src_title}"')
        if src_file:
            cit_parts.append(src_file)
        citation = f" [ref: {' · '.join(cit_parts)}]" if cit_parts else ""
        sections.append(f"**Note {i}**{citation}:\n{doc[:400]}")

    header = f"Found {len(docs)} notes about '{topic}':\n"
    return header + "\n\n".join(sections)


def create_event(
    title: str,
    date: str,
    time: str = "00:00",
    location: str = "",
    description: str = "",
) -> str:
    import schedule_manager
    from datetime import datetime
    # Normalise "H:MM" → "HH:MM"
    if time and len(time) == 4 and time[1] == ":":
        time = "0" + time

    dt = None
    # 1) Strict ISO first — fast path when model honours the schema
    try:
        dt = datetime.fromisoformat(f"{date}T{time}")
    except ValueError:
        dt = None

    # 2) Natural-language fallback — model often outputs "tomorrow", "Friday",
    #    "next Monday" instead of YYYY-MM-DD. dateparser handles all of those
    #    in many languages.
    if dt is None:
        try:
            import dateparser
            combined = f"{date} {time}".strip()
            dt = dateparser.parse(
                combined,
                settings={"PREFER_DATES_FROM": "future"},
            )
        except Exception:
            dt = None

    if dt is None:
        return f"Could not parse date/time: {date} {time}"

    schedule_manager.create_event(
        title=title, dt=dt, location=location, description=description, source="agent"
    )
    time_str = dt.strftime("%B %d, %Y at %H:%M")
    loc_str = f" @ {location}" if location else ""
    return f"Event created: '{title}' on {time_str}{loc_str}"


def get_schedule(days: int = 7) -> str:
    import schedule_manager
    return schedule_manager.format_upcoming_text(days=days)


def list_tasks(filter: str = "pending", priority: str = "any") -> str:
    """Return a human-readable list of tasks from tasks.json with optional filters."""
    from datetime import date
    tasks = _load_tasks()
    if not tasks:
        return "You don't have any tasks yet. Try: 'Create a task: …, high priority'."

    today_iso = date.today().isoformat()

    def keep(t: dict) -> bool:
        # Honour explicit status field if present; fall back to legacy `done` bool
        status = t.get("status") or ("done" if t.get("done") else "pending")
        if status not in ("pending", "done", "failed"):
            status = "pending"
        done = (status == "done")
        due = t.get("due_date")
        if filter == "done" and not done:
            return False
        if filter == "pending" and status != "pending":
            return False
        if filter == "today" and (done or (due and due != today_iso)):
            return False
        if filter == "overdue" and (done or not due or due >= today_iso):
            return False
        if priority != "any" and t.get("priority", "medium") != priority:
            return False
        return True

    filtered = [t for t in tasks if keep(t)]
    if not filtered:
        return f"No tasks matching filter='{filter}', priority='{priority}'."

    # Sort: priority desc (high → low), then due_date asc
    pri_rank = {"high": 0, "medium": 1, "low": 2}
    filtered.sort(key=lambda t: (
        pri_rank.get(t.get("priority", "medium"), 1),
        t.get("due_date") or "9999-99-99",
    ))

    lines = [f"You have {len(filtered)} task(s):\n"]
    for t in filtered:
        pri = t.get("priority", "medium")
        mark = "[x]" if t.get("done") else "[ ]"
        meta = []
        if t.get("due_date"):
            meta.append(f"due {t['due_date']}")
        if t.get("category") and t["category"] != "general":
            meta.append(t["category"])
        meta_str = f" ({', '.join(meta)})" if meta else ""
        lines.append(f"  {mark} [{pri}] {t.get('title', '')}{meta_str}")
    return "\n".join(lines)


def _extract_actions_heuristic(notes_blob: str, max_items: int = 8) -> list:
    """Fallback when the LLM extract crashes or returns no JSON.
    Pulls bullet/numbered items and imperative-verb sentences from the raw notes.
    """
    import re as _re
    candidates: list = []
    seen: set = set()
    # Bullets and numbered items first
    for m in _re.finditer(r"^[\s\-*•\d.)]+\s*(.+?)$", notes_blob, _re.MULTILINE):
        line = m.group(1).strip(" .;,")
        if 4 <= len(line) <= 120 and line.lower() not in seen:
            seen.add(line.lower())
            candidates.append(line)
    # Imperative-verb sentences (Confirm / Buy / Renew / Book / Download / Call)
    verb_re = _re.compile(
        r"\b(confirm|buy|renew|book|download|call|schedule|reserve|order|"
        r"pack|pick\s+up|charge|update|подтверд|купи|обнови|закаж|"
        r"забронир|оформ|скача)\w*\b[^.\n;]{2,80}",
        _re.IGNORECASE,
    )
    for m in verb_re.finditer(notes_blob):
        line = m.group(0).strip(" .;,")
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        candidates.append(line)
        if len(candidates) >= max_items * 2:
            break

    high_words = ("passport", "visa", "flight", "renew", "deadline",
                  "паспорт", "виза", "перел", "рейс")
    actions: list = []
    for c in candidates[:max_items]:
        cl = c.lower()
        pri = "high" if any(w in cl for w in high_words) else "medium"
        actions.append({"title": c[:80], "priority": pri, "due_date": None})
    return actions


def prepare_for_event(
    topic: str,
    deadline: Optional[str] = None,
    _vector_store=None,
    _model_generate=None,
) -> str:
    """Pull notes about `topic`, LLM-extract every blocker, create a task per item.

    Returns a markdown summary ending with a 'Sources:' citation line.
    """
    if _vector_store is None:
        return "Preparation planner unavailable: vector store not initialised."

    res   = _vector_store.search(topic, n_results=5)
    docs  = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    if not docs:
        return (
            f"No notes found about '{topic}'. "
            "Add notes about the trip/event first, then ask again."
        )

    # Build LLM context + collect citation titles for the trailing Sources line.
    # Only keep titles that look like real note headings — short, not full
    # sentences. Placeholder fallbacks ("note 1", long summaries) are used in
    # the LLM context but kept OUT of the user-facing Sources line.
    ctx_parts: list = []
    sources:   list = []

    def _looks_like_title(s: str) -> bool:
        if not s:
            return False
        s = s.strip()
        if not (3 <= len(s) <= 60):
            return False
        # Full sentences = description, not title
        if s.endswith(".") and " " in s and len(s.split()) > 6:
            return False
        return True

    for i, (doc, meta) in enumerate(zip(docs, metas), 1):
        raw_title = (meta.get("source_title") or "").strip()
        raw_sum   = (meta.get("summary") or "").strip()
        # Context label: pick whatever's available so the LLM can read structure
        ctx_label = raw_title or raw_sum[:80] or f"note {i}"
        ctx_parts.append(f"[Note {i}: {ctx_label}]\n{doc[:600]}")
        # Sources line: be strict — only clean, short, distinct titles
        for cand in (raw_title, raw_sum):
            if _looks_like_title(cand) and cand not in sources:
                sources.append(cand)
                break

    notes_blob = "\n\n".join(ctx_parts)
    today_iso  = datetime.now().date().isoformat()
    deadline_line = f"Event date: {deadline}. " if deadline else ""

    # Two-stage extraction:
    #  1. LLM extracts JSON. We DO NOT pass GBNF grammar here — switching
    #     grammars mid-session in llama.cpp triggers native-layer crashes
    #     (access violations) on Windows when called inside an active
    #     tool-call execution context.
    #  2. If the LLM call fails or returns no parseable JSON, fall back to
    #     a deterministic heuristic over the raw notes so the demo never
    #     ends with "Could not analyse".
    actions: list = []
    raw = ""
    if _model_generate is not None:
        extract_prompt = (
            f"Today is {today_iso}. {deadline_line}"
            f'Below are the user\'s notes about "{topic}". '
            f"Extract every concrete action item that must be completed BEFORE this event. "
            f"Skip travel-day activities (sightseeing, restaurants, packing). "
            f"Keep blockers: bookings to confirm, documents to renew, things to buy/download, "
            f"appointments, deposits.\n\n"
            f"Output a SINGLE JSON object on one line, NOTHING else, no markdown fence, no prose:\n"
            f'{{"actions":[{{"title":"...","priority":"high","due_date":null}}]}}\n\n'
            f"Rules: title under 70 chars imperative voice; priority is one of high/medium/low "
            f"(high = trip-blocking like passport/flight/visa); due_date is YYYY-MM-DD or null; "
            f"max 8 items.\n\n"
            f"Notes:\n{notes_blob}"
        )
        try:
            raw = _model_generate(
                [{"role": "user", "content": extract_prompt}],
                temperature=0.1,
                max_new_tokens=600,
            )
        except Exception as e:
            print(f"[prepare_for_event] LLM extract failed: {e} — falling back to heuristic")
            raw = ""

    if raw:
        try:
            data = json.loads(raw.strip())
            actions = data.get("actions", []) or []
        except Exception:
            import re as _re
            m = _re.search(r"\{[\s\S]*\}", raw)
            if m:
                try:
                    actions = (json.loads(m.group(0)).get("actions") or [])
                except Exception:
                    actions = []

    if not actions:
        actions = _extract_actions_heuristic(notes_blob)

    if not actions:
        return (
            f"Found {len(docs)} note(s) about '{topic}' but couldn't extract "
            f"clear action items. Try rephrasing or adding more detail to the notes."
        )

    # Create one real task per extracted action.
    created: list = []
    for a in actions[:8]:
        title = str(a.get("title") or "").strip()
        if not title:
            continue
        pri  = a.get("priority") or "medium"
        if pri not in ("high", "medium", "low"):
            pri = "medium"
        due  = a.get("due_date")
        if due in (None, "", "null"):
            due = None
        create_task(
            title=title,
            priority=pri,
            description=f"Auto-extracted from notes about '{topic}'",
            due_date=due,
            category="prep",
            _vector_store=_vector_store,
        )
        created.append({"title": title, "priority": pri, "due_date": due})

    # Sort high → medium → low for the chat reply
    pri_rank = {"high": 0, "medium": 1, "low": 2}
    created.sort(key=lambda c: pri_rank.get(c["priority"], 1))

    lines = [
        f"Based on your notes, {len(created)} thing(s) need attention before **{topic}**:",
        "",
    ]
    for i, c in enumerate(created, 1):
        due_str = f" — by {c['due_date']}" if c["due_date"] else ""
        lines.append(f"{i}. {c['title']} [{c['priority']}]{due_str}")
    lines.append("")
    lines.append("Added to your task list.")
    if sources:
        lines.append("")
        lines.append(f"Sources: {', '.join(sources[:5])}")
    return "\n".join(lines)


def start_quiz(
    topic: str,
    n_questions: int = 5,
    difficulty: str = "medium",
    _vector_store=None,
    _model_generate=None,
) -> str:
    import quiz_engine
    n_questions = max(1, min(10, n_questions))

    # Pull education notes on this topic from vector store
    notes_text = ""
    if _vector_store:
        results = _vector_store.search(topic, n_results=8, category_filter="education")
        docs = results.get("documents", [[]])[0]
        if not docs:
            # Broaden search without category filter
            results = _vector_store.search(topic, n_results=5)
            docs = results.get("documents", [[]])[0]
        notes_text = "\n\n".join(docs)

    if not notes_text:
        return (
            f"No notes found on '{topic}'. "
            "Add some study notes first (use the Add Note tab or import your notes)."
        )

    session = quiz_engine.create_session(
        notes_text=notes_text,
        topic=topic,
        n=n_questions,
        difficulty=difficulty,
        model_generate=_model_generate,
    )

    if not session.questions:
        return "Could not generate questions from the available notes. Try a different topic."

    q = session.questions[0]
    lines = [
        f"📚 **Quiz: {topic}** ({len(session.questions)} questions, {difficulty})",
        "",
        f"**Question 1/{len(session.questions)}:** {q.question}",
        "",
        "_(Go to the Study tab for the full interactive quiz experience)_",
    ]
    return "\n".join(lines)


def create_goal(
    title: str,
    description: str = "",
    auto_link_threshold: float = 0.45,
    _vector_store=None,
    _goals_repo: Optional[GoalsRepository] = None,
) -> str:
    """Create a goal and auto-link semantically similar notes.

    Returns a short markdown summary the chat surfaces to the user. The graph
    tab listens on a rebuild hook and refreshes its star nodes automatically.
    """
    title = (title or "").strip()
    if not title:
        return "Goal needs a title — try: 'set a goal: ship the iOS app by Q3'."

    repo = _goals_repo or GoalsRepository()

    # Auto-suggest linked notes from semantic similarity to title+description
    linked: list = []
    preview: list = []
    if _vector_store is not None:
        try:
            ranked = repo.suggest_links(
                _vector_store, title, description or "", n_results=10,
            )
        except Exception:
            ranked = []
        # Resolve note labels for the chat reply
        id_to_label: dict = {}
        try:
            raw = _vector_store.notes_col.get(include=["metadatas"])
            for nid, meta in zip(raw.get("ids", []), raw.get("metadatas", [])):
                meta = meta or {}
                lbl = (meta.get("source_title")
                       or meta.get("summary", "")[:60]
                       or nid[:12])
                id_to_label[nid] = lbl
        except Exception:
            pass
        for nid, sim in ranked:
            if sim >= auto_link_threshold:
                linked.append(nid)
                preview.append(f"- {id_to_label.get(nid, nid[:12])} (similarity {sim:.2f})")

    goal = repo.create(
        title=title, description=description or "", linked_note_ids=linked,
    )

    _trigger_graph_rebuild()

    lines = [f"Goal **{goal.title}** created."]
    if description:
        lines.append(description.strip())
    if linked:
        lines.append("")
        lines.append(
            f"Auto-linked {len(linked)} note(s) (similarity ≥ {auto_link_threshold:.2f}):"
        )
        lines.extend(preview[:8])
        lines.append("")
        lines.append("Open the Graph tab to tweak which notes are attached.")
    else:
        lines.append("")
        lines.append(
            "No notes matched closely enough for auto-linking. "
            "Open the Graph tab → click the goal star → Edit goal to attach notes manually."
        )
    return "\n".join(lines)


def list_goals(
    status: str = "active",
    _goals_repo: Optional[GoalsRepository] = None,
) -> str:
    repo = _goals_repo or GoalsRepository()
    sel = None if status == "all" else status
    goals = repo.list(status=sel)
    if not goals:
        return (
            "No goals yet. Try: 'create a goal: become fluent in Spanish'."
            if sel != "active"
            else "No active goals. Try: 'create a goal: …'."
        )
    lines = [f"You have {len(goals)} goal(s):", ""]
    for g in goals:
        n = len(g.linked_note_ids)
        when = g.created_at.strftime("%b %d") if g.created_at else ""
        lines.append(f"- **{g.title}** — {n} linked note(s) · {when}")
        if g.description:
            snip = g.description.strip().splitlines()[0][:120]
            lines.append(f"   {snip}")
    return "\n".join(lines)


# ── Registry: maps tool name → callable ───────────────────────────────────────

def make_registry(vector_store=None, note_pipeline=None, model_generate=None) -> dict:
    """Build a registry with injected dependencies."""
    goals_repo = GoalsRepository()

    def _create_task(**kwargs):
        return create_task(**kwargs, _vector_store=vector_store)

    def _create_goal(**kwargs):
        return create_goal(
            **kwargs, _vector_store=vector_store, _goals_repo=goals_repo,
        )

    def _list_goals(**kwargs):
        return list_goals(**kwargs, _goals_repo=goals_repo)

    def _search_notes(**kwargs):
        return search_notes(
            **kwargs, _vector_store=vector_store, _model_generate=model_generate,
        )

    def _organize_note(**kwargs):
        return organize_note(**kwargs, _note_pipeline=note_pipeline, _vector_store=vector_store)

    def _extract_contacts(**kwargs):
        return extract_contacts(**kwargs, _vector_store=vector_store)

    def _summarize_topic(**kwargs):
        return summarize_topic(
            **kwargs, _vector_store=vector_store, _model_generate=model_generate,
        )

    def _start_quiz(**kwargs):
        return start_quiz(**kwargs, _vector_store=vector_store, _model_generate=model_generate)

    def _prepare_for_event(**kwargs):
        return prepare_for_event(
            **kwargs, _vector_store=vector_store, _model_generate=model_generate
        )

    return {
        "create_task": _demo_gate(_create_task, "Creating tasks"),
        "search_notes": _search_notes,
        "organize_note": _demo_gate(_organize_note, "Saving notes"),
        "extract_contacts": _extract_contacts,
        "summarize_topic": _summarize_topic,
        "create_event": _demo_gate(create_event, "Creating calendar events"),
        "get_schedule": get_schedule,
        "list_tasks": list_tasks,
        "start_quiz": _start_quiz,
        "prepare_for_event": _prepare_for_event,
        "create_goal": _demo_gate(_create_goal, "Creating goals"),
        "list_goals": _list_goals,
    }
