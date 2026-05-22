"""
Multimodal pipeline: photo of notes/whiteboards → structured text.
Uses Gemma 4's native vision capability — no external OCR needed.
"""
import re
import uuid
from pathlib import Path
from typing import Optional

from PIL import Image

import config
from schemas import Note, make_title

EXTRACTION_PROMPT = """\
Look at this image carefully. It may be a photo of handwritten notes, a whiteboard, \
a receipt, a business card, a sticky note, or a screenshot of text.

Extract ALL visible text and information, then respond using EXACTLY this format:

RAW_TEXT: <exact transcription of all visible text>
CATEGORY: <one of: todo, urgent, shopping, watchlist, education, meeting, contact, idea, health, finance, travel, reminder, event, reference>
SUMMARY: <one sentence describing what this note is about>
KEY_ITEMS: <bullet points of actionable items or key information, separated by |>
PEOPLE_MENTIONED: <names if any, or "none">
DATES_MENTIONED: <dates or times if any, or "none">
ACTION_REQUIRED: <yes or no>
STRUCTURED: <clean, well-formatted version of the content>

Be thorough — capture everything visible in the image."""

# Legacy aliases the model might return → canonical category
_CATEGORY_ALIASES = {
    "task": "todo",
    "tasks": "todo",
    "grocery": "shopping",
    "groceries": "shopping",
    "watch": "watchlist",
    "study": "education",
    "learning": "education",
    "medical": "health",
    "money": "finance",
    "budget": "finance",
    "trip": "travel",
    "calendar": "event",
    "note": "reference",
    "general": "reference",
}


def _parse_extraction(raw_output: str) -> dict:
    """Parse the model's structured image extraction response."""
    def _field(name: str, default: str = "") -> str:
        pattern = rf"^{name}:\s*(.+)$"
        m = re.search(pattern, raw_output, re.MULTILINE | re.IGNORECASE)
        return m.group(1).strip() if m else default

    # STRUCTURED is always the last field — greedy grab captures all lines
    structured_m = re.search(
        r"^STRUCTURED:\s*(.+)", raw_output,
        re.MULTILINE | re.IGNORECASE | re.DOTALL
    )
    structured = structured_m.group(1).strip() if structured_m else ""

    items_raw = _field("KEY_ITEMS", "")
    items = [i.strip() for i in items_raw.split("|") if i.strip()]

    people_raw = _field("PEOPLE_MENTIONED", "none")
    people = [] if people_raw.lower() == "none" else [p.strip() for p in people_raw.split(",")]

    dates_raw = _field("DATES_MENTIONED", "none")
    dates = [] if dates_raw.lower() == "none" else [d.strip() for d in dates_raw.split(",")]

    category = _field("CATEGORY", "reference").lower().strip()
    category = _CATEGORY_ALIASES.get(category, category)
    if category not in config.NOTE_CATEGORIES:
        category = "reference"

    return {
        "raw_text": _field("RAW_TEXT", ""),
        "category": category,
        "summary": _field("SUMMARY", "Image note"),
        "key_items": items,
        "people": people,
        "dates": dates,
        "action_required": _field("ACTION_REQUIRED", "no").lower() == "yes",
        "structured": structured or _field("RAW_TEXT", ""),
    }


def extract_from_image(
    image_path: str,
    model_generate=None,
    vector_store=None,
    note_id: Optional[str] = None,
    source_title: str = "",
) -> dict:
    """
    Process an image file through Gemma 4 multimodal vision.

    Returns structured dict with extracted content.
    Stores result in vector_store if provided.
    """
    if not note_id:
        note_id = f"img_{str(uuid.uuid4())[:8]}"

    fallback = {
        "id": note_id,
        "source": image_path,
        "raw_text": "",
        "category": "reference",
        "summary": "Image note (could not extract)",
        "key_items": [],
        "people": [],
        "dates": [],
        "action_required": False,
        "structured": "",
        "error": None,
    }

    if not Path(image_path).exists():
        fallback["error"] = f"Image file not found: {image_path}"
        return fallback

    if model_generate is None:
        fallback["error"] = "Model not loaded — cannot process image"
        return fallback

    try:
        image = Image.open(image_path).convert("RGB")
    except Exception as e:
        fallback["error"] = f"Cannot open image: {e}"
        return fallback

    try:
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image"},
                    {"type": "text", "text": EXTRACTION_PROMPT},
                ],
            }
        ]
        raw_output = model_generate(messages, images=[image])
        # When the model_manager has no mmproj loaded it returns a friendly
        # placeholder instead of a real extraction — surface that to the UI.
        if (raw_output or "").lower().startswith("vision is unavailable"):
            fallback["error"] = (
                "Vision adapter not loaded. Drop a Gemma 4 mmproj GGUF "
                "into ./models/ and restart to enable photo input."
            )
            return fallback
        parsed = _parse_extraction(raw_output)
    except Exception as e:
        fallback["error"] = f"Vision extraction failed: {e}"
        return fallback

    result = {
        "id": note_id,
        "source": image_path,
        **parsed,
        "error": None,
    }

    if vector_store is not None and result["structured"]:
        img_filename = Path(image_path).name
        title = source_title or make_title(
            result["structured"], result.get("raw_text", ""), result["summary"]
        )
        category = result["category"] if result["category"] in config.NOTE_CATEGORIES else "reference"
        note = Note(
            id=note_id,
            title=title[:80],
            raw=result.get("raw_text") or result["structured"],
            structured=result["structured"],
            category=category,
            category_source="llm",
            priority="medium",
            summary=result["summary"][:500],
            people=result.get("people") or [],
            dates=result.get("dates") or [],
            tags=result.get("tags") or [],
            tasks=result.get("key_items") or [],
            source="image",
            source_file=img_filename,
        )
        vector_store.add_note(
            note_id=note.id,
            text=note.document_text(),
            metadata=note.to_chroma_metadata(),
        )

    return result
