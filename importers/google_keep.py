"""
Google Keep importer — parses JSON files from Google Takeout.

How to export from Google Keep:
  1. Go to https://takeout.google.com
  2. Click "Deselect all", then scroll to "Keep" and check it
  3. Click "Next step" → "Create export"
  4. Download the .zip, open it, find the "Keep/" folder
  5. Upload the .json files (or the whole Keep/ folder as a .zip)

Each note is a separate .json file with this structure:
  {
    "title": "Note title",
    "textContent": "Note body text",
    "labels": [{"name": "label1"}],
    "isPinned": false,
    "isArchived": false,
    "isTrashed": false,
    "color": "DEFAULT",
    "userEditedTimestampUsec": 1234567890000000,
    "attachments": [{"filePath": "...", "mimetype": "image/jpeg"}]
  }

A Takeout zip may also contain a single takeout-*.json with all notes
under data.keep.notes[].
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


def parse_single_json(data: dict, filename: str = "") -> Optional[dict]:
    """Parse one Google Keep note JSON dict."""
    if data.get("isTrashed"):
        return None

    title = data.get("title", "").strip()
    body = data.get("textContent", "").strip()

    # List notes have "listContent" instead of "textContent"
    if not body and "listContent" in data:
        items = data["listContent"]
        checked = [f"- [x] {i['text']}" for i in items if i.get("isChecked")]
        unchecked = [f"- [ ] {i['text']}" for i in items if not i.get("isChecked")]
        body = "\n".join(unchecked + checked)

    if not title and not body:
        return None

    # Infer title from body first line if missing
    if not title and body:
        first_line = body.splitlines()[0].strip()
        title = first_line[:80]

    raw = f"{title}\n\n{body}" if (title and body) else (title or body)

    # Parse timestamp
    created_at = None
    ts_usec = data.get("userEditedTimestampUsec") or data.get("createdTimestampUsec")
    if ts_usec:
        try:
            created_at = datetime.fromtimestamp(
                int(ts_usec) / 1_000_000, tz=timezone.utc
            ).isoformat()
        except Exception:
            pass

    labels = [lb.get("name", "") for lb in data.get("labels", []) if lb.get("name")]
    attachments = [a.get("filePath", "") for a in data.get("attachments", [])]

    return {
        "title": title,
        "body": body,
        "raw": raw,
        "source": "google_keep",
        "filename": filename,
        "labels": labels,
        "is_pinned": data.get("isPinned", False),
        "is_archived": data.get("isArchived", False),
        "color": data.get("color", "DEFAULT"),
        "created_at": created_at,
        "attachments": attachments,
    }


def parse_file(path: Path) -> list:
    """
    Parse a Google Keep JSON file. Returns a list because a Takeout JSON
    bundle may contain multiple notes.
    """
    # Guard against huge Takeout dumps — a 100+ MB single JSON file would
    # otherwise blow up memory and then drag the entire bundle through the
    # LLM pipeline note-by-note. 50 MB is generous for any real Keep export.
    try:
        size_mb = path.stat().st_size / (1024 * 1024)
    except OSError:
        size_mb = 0
    if size_mb > 50:
        return [{
            "error": (
                f"{path.name}: {size_mb:.0f} MB exceeds 50 MB cap — "
                "split the Takeout bundle into per-note JSON files first."
            ),
            "filename": path.name,
            "raw": "",
        }]

    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception as e:
        return [{"error": str(e), "filename": path.name, "raw": ""}]

    # Single note format
    if "textContent" in data or "listContent" in data or "title" in data:
        note = parse_single_json(data, filename=path.name)
        return [note] if note else []

    # Takeout bundle: might be {"notes": [...]} or nested deeper
    notes_list = (
        data.get("notes")
        or data.get("keep", {}).get("notes")
        or []
    )
    if notes_list:
        results = []
        for item in notes_list:
            note = parse_single_json(item, filename=path.name)
            if note:
                results.append(note)
        return results

    return []


def parse_files(paths: list) -> list:
    results = []
    for p in paths:
        results.extend(parse_file(p))
    return results
