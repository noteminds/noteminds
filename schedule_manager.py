"""
Schedule manager — extracts dates/times from notes and maintains a calendar.

Uses `dateparser` for natural language date parsing:
  "thursday 2pm", "next monday", "june 15 at 3pm", "завтра в 18:00" etc.

Storage: schedule.json (same pattern as tasks.json)
"""
import json
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import config

# ── Date extraction ───────────────────────────────────────────────────────────

# Regex patterns that hint a datetime is nearby in text
_DATE_HINTS = re.compile(
    r"""
    \b(
        monday|tuesday|wednesday|thursday|friday|saturday|sunday|
        понедельник|вторник|среда|четверг|пятница|суббота|воскресенье|
        today|tomorrow|yesterday|сегодня|завтра|вчера|
        next\s+\w+|через\s+\w+|
        january|february|march|april|may|june|july|august|
        september|october|november|december|
        январ|феврал|март|апрел|май|июн|июл|август|
        сентябр|октябр|ноябр|декабр|
        \d{1,2}[\/\.\-]\d{1,2}(?:[\/\.\-]\d{2,4})?|  # 15/06 or 15.06.2026
        \d{4}[\/\.\-]\d{2}[\/\.\-]\d{2}|               # 2026-06-15
        \d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?\w+        # 15th June
    )
    """,
    re.VERBOSE | re.IGNORECASE,
)

_TIME_HINTS = re.compile(
    r"\b(\d{1,2}:\d{2}(?:\s*[aApP][mM])?|\d{1,2}\s*[aApP][mM]|"
    r"\d{1,2}[.:]\d{2})\b"
)


def extract_datetimes(text: str) -> list[dict]:
    """
    Find all date/time mentions in text.
    Returns list of {"raw": str, "dt": datetime, "context": str}.
    """
    try:
        import dateparser
    except ImportError:
        return _extract_with_regex(text)

    results = []
    # Split into sentences for better context
    sentences = re.split(r"[.!?\n]+", text)
    seen_dts = set()

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if not (_DATE_HINTS.search(sentence) or _TIME_HINTS.search(sentence)):
            continue

        # Try to parse the whole sentence as a date reference
        dt = dateparser.parse(
            sentence,
            settings={
                "PREFER_DATES_FROM": "future",
                "RETURN_AS_TIMEZONE_AWARE": False,
                "PREFER_DAY_OF_MONTH": "first",
            },
        )
        if dt and dt.year >= datetime.now().year:
            key = dt.strftime("%Y-%m-%d %H:%M")
            if key not in seen_dts:
                seen_dts.add(key)
                results.append({
                    "raw": sentence[:120],
                    "dt": dt,
                    "context": sentence,
                })

    return results


def _extract_with_regex(text: str) -> list[dict]:
    """Fallback when dateparser is not installed — extracts ISO dates only."""
    results = []
    iso_pattern = re.compile(r"\b(\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2})?)\b")
    for m in iso_pattern.finditer(text):
        try:
            dt = datetime.fromisoformat(m.group(1))
            results.append({"raw": m.group(1), "dt": dt, "context": text[max(0, m.start()-30):m.end()+30]})
        except ValueError:
            continue
    return results


# ── Storage ───────────────────────────────────────────────────────────────────

def _load() -> list:
    path = Path(config.SCHEDULE_FILE)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def _save(events: list):
    Path(config.SCHEDULE_FILE).write_text(
        json.dumps(events, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


# ── CRUD ──────────────────────────────────────────────────────────────────────

def create_event(
    title: str,
    dt: datetime,
    location: str = "",
    description: str = "",
    note_id: str = "",
    source: str = "note",
) -> dict:
    event = {
        "id": str(uuid.uuid4())[:8],
        "title": title,
        "datetime": dt.isoformat(),
        "date": dt.strftime("%Y-%m-%d"),
        "time": dt.strftime("%H:%M"),
        "location": location,
        "description": description,
        "note_id": note_id,
        "source": source,
        "created_at": datetime.now().isoformat(),
        "done": False,
    }
    events = _load()
    # Avoid duplicates: same title + same date
    for e in events:
        if e["title"] == title and e["date"] == event["date"]:
            return e
    events.append(event)
    # Keep sorted by datetime
    events.sort(key=lambda e: e["datetime"])
    _save(events)
    return event


def get_upcoming(days: int = 7) -> list:
    """Return events in the next `days` days, sorted ascending."""
    now = datetime.now()
    cutoff = now + timedelta(days=days)
    events = _load()
    upcoming = []
    for e in events:
        try:
            dt = datetime.fromisoformat(e["datetime"])
            if now <= dt <= cutoff and not e.get("done"):
                upcoming.append(e)
        except Exception:
            continue
    return upcoming


def get_all_events() -> list:
    """Return all events sorted by datetime."""
    return sorted(_load(), key=lambda e: e.get("datetime", ""))


def mark_done(event_id: str) -> bool:
    events = _load()
    for e in events:
        if e["id"] == event_id:
            e["done"] = True
            _save(events)
            return True
    return False


# ── Auto-schedule from note ───────────────────────────────────────────────────

def auto_schedule_from_note(note_result: dict) -> list[dict]:
    """
    Given a processed note dict, extract any dates and create calendar events.
    Returns list of created event dicts.
    """
    created = []
    raw = note_result.get("raw", "")
    title = note_result.get("summary", raw[:60])
    note_id = note_result.get("id", "")

    datetimes = extract_datetimes(raw)
    for item in datetimes:
        dt: datetime = item["dt"]
        # Skip if time is midnight (likely date-only, less precise)
        if dt.hour == 0 and dt.minute == 0 and ":" not in item["raw"]:
            # Still create event but mark as all-day
            pass
        event = create_event(
            title=title,
            dt=dt,
            description=item["context"][:200],
            note_id=note_id,
            source="auto",
        )
        created.append(event)

    return created


# ── Formatting ────────────────────────────────────────────────────────────────

def format_upcoming_text(days: int = 7) -> str:
    events = get_upcoming(days)
    if not events:
        return f"No upcoming events in the next {days} days."
    lines = [f"Upcoming {days} days ({len(events)} events):\n"]
    for e in events:
        dt_str = f"{e['date']} {e['time']}"
        loc = f" @ {e['location']}" if e.get("location") else ""
        lines.append(f"• {dt_str}{loc} — {e['title']}")
    return "\n".join(lines)
