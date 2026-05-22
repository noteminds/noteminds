"""
Text note processing pipeline.
Takes raw note text → Gemma 4 categorization → strict Note model → ChromaDB.

The dict returned by process_note is `Note.model_dump(mode="json")` plus a
non-persisted "scheduled_events" key. All persisted fields go through the
schema in schemas.py — never write metadata to ChromaDB by hand here.
"""
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

import config
from schemas import Note, make_title

CATEGORIZATION_PROMPT = """\
Analyze the following note and structure it precisely.

NOTE:
{raw_text}

Respond using EXACTLY this format (one item per line, no extra text):
CATEGORY: <one of: todo, urgent, shopping, watchlist, education, meeting, contact, idea, health, finance, travel, reminder, event, reference>
SUMMARY: <one sentence summary>
PRIORITY: <high, medium, or low>
TASKS: <comma-separated action items, or "none">
PEOPLE: <comma-separated names, or "none">
DATES: <comma-separated dates/times, or "none">
TAGS: <comma-separated relevant tags>
STRUCTURED: <cleaned up, well-formatted version of the note>"""


def _parse_categorization(raw_output: str, fallback_text: str) -> dict:
    """Extract fields from the model's structured response."""
    def _field(name: str, default: str = "") -> str:
        pattern = rf"^{name}:\s*(.+)$"
        m = re.search(pattern, raw_output, re.MULTILINE | re.IGNORECASE)
        return m.group(1).strip() if m else default

    # STRUCTURED is always the last field — greedy grab captures all lines
    structured_match = re.search(
        r"^STRUCTURED:\s*(.+)", raw_output,
        re.MULTILINE | re.IGNORECASE | re.DOTALL
    )
    structured = structured_match.group(1).strip() if structured_match else fallback_text

    tasks_raw = _field("TASKS", "none")
    tasks = [] if tasks_raw.lower() == "none" else [t.strip() for t in tasks_raw.split(",")]

    people_raw = _field("PEOPLE", "none")
    people = [] if people_raw.lower() == "none" else [p.strip() for p in people_raw.split(",")]

    dates_raw = _field("DATES", "none")
    dates = [] if dates_raw.lower() == "none" else [d.strip() for d in dates_raw.split(",")]

    tags_raw = _field("TAGS", "")
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

    category = _field("CATEGORY", "reference").lower()
    if category not in config.NOTE_CATEGORIES:
        category = "reference"

    priority = _field("PRIORITY", "medium").lower()
    if priority not in config.PRIORITY_LEVELS:
        priority = "medium"

    return {
        "category": category,
        "summary": _field("SUMMARY", fallback_text[:100]),
        "priority": priority,
        "tasks": tasks,
        "people": people,
        "dates": dates,
        "tags": tags,
        "structured": structured,
    }


def process_note(
    raw_text: str,
    source: str = "manual",
    model_generate=None,
    vector_store=None,
    note_id: Optional[str] = None,
    source_file: str = "",    # original filename e.g. "my_notes.txt"
    source_title: str = "",   # note title extracted by importer
    update_graph: bool = True,
) -> dict:
    """
    Process a text note:
      1. Call Gemma 4 to categorize and structure it
      2. Store in ChromaDB
      3. Return structured dict

    model_generate: callable from model_manager.generate
    vector_store:   NoteVectorStore instance
    """
    if not note_id:
        note_id = str(uuid.uuid4())[:8]

    parsed: dict = {
        "category": "reference",
        "summary": raw_text[:100],
        "priority": "medium",
        "tasks": [],
        "people": [],
        "dates": [],
        "tags": [],
        "structured": raw_text,
    }

    if model_generate is not None:
        try:
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You are a precise note categorization assistant. "
                        "Always respond using EXACTLY the format requested — "
                        "one field per line, no extra commentary."
                    ),
                },
                {
                    "role": "user",
                    "content": CATEGORIZATION_PROMPT.format(raw_text=raw_text),
                },
            ]
            raw_output = model_generate(messages)
            parsed.update(_parse_categorization(raw_output, raw_text))
        except Exception as e:
            print(f"Note categorization failed: {e} — saving as-is")

    now = datetime.now(timezone.utc)
    title = source_title or make_title(parsed["structured"], raw_text, parsed["summary"])
    note = Note(
        id=note_id,
        title=title[:80],
        raw=raw_text,
        structured=parsed["structured"],
        category=parsed["category"],
        category_source="llm",
        priority=parsed["priority"],
        summary=parsed["summary"][:500],
        tags=parsed["tags"],
        tasks=parsed["tasks"],
        people=parsed["people"],
        dates=parsed["dates"],
        source=source,
        source_file=source_file,
        status="active",
        created_at=now,
        updated_at=now,
    )

    if vector_store is not None:
        vector_store.add_note(
            note_id=note.id,
            text=note.document_text(),
            metadata=note.to_chroma_metadata(),
        )
        # Incrementally patch graph.json so the new note has neighbours in the
        # Related-pane even before the next full rebuild. Best-effort: never
        # raise — the next rebuild click would recover anyway.
        if update_graph:
            try:
                import graph as _graph_mod
                _graph_mod.add_note_to_graph(note.id, vector_store)
            except Exception as _e:
                print(f"  Incremental graph update skipped: {_e}")

    result = note.model_dump(mode="json")
    # Auto-schedule: if note contains dates, create calendar events
    result["scheduled_events"] = _auto_schedule(result)
    return result


def _auto_schedule(note_result: dict) -> list:
    """
    Silently try to extract dates and create calendar events.
    Never raises — schedule creation is best-effort.
    """
    # Only auto-schedule for time-sensitive categories
    schedulable = {"meeting", "event", "reminder", "urgent", "todo", "travel", "health"}
    if note_result.get("category") not in schedulable:
        return []
    if not note_result.get("dates"):
        return []

    try:
        import schedule_manager
        events = schedule_manager.auto_schedule_from_note(note_result)
        if events:
            titles = [e["title"][:40] for e in events]
            print(f"  Auto-scheduled {len(events)} event(s): {titles}")
        return events
    except Exception as e:
        print(f"  Auto-schedule skipped: {e}")
        return []


def batch_process_notes(
    notes: list,
    model_generate=None,
    vector_store=None,
    progress_callback=None,
) -> list:
    """Process a list of raw note strings. Returns list of structured dicts."""
    results = []
    for i, raw in enumerate(notes):
        if progress_callback:
            progress_callback(i, len(notes))
        # update_graph=False — bulk callers (Import tab) trigger one full
        # rebuild after the batch, which is cheaper than N incremental updates.
        result = process_note(raw, source="batch", model_generate=model_generate,
                              vector_store=vector_store, update_graph=False)
        results.append(result)
    return results
