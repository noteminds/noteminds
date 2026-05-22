"""
Apple Notes importer with dual-mode AI note splitting.

Two splitting strategies, auto-selected by content analysis:

  BOUNDARY-DETECTION mode  — for chaotic personal notes written without structure
    Input:  "call dentist\nbuy milk\nPython\nmeeting fri 3pm sarah"
    Output: 4 separate notes (AI detects semantic breaks between unrelated entries)
    Batches: up to 3 000 chars sent per AI call; overlap prevents cross-boundary cuts

  STRUCTURE-EXTRACTION mode — for long-form technical / educational content
    Input:  a Python tutorial, medical lecture notes, study guide with headings
    Output: one note per section/chapter — sections can be 4 000+ chars each
    Logic:  regex splits on headings first; AI used only for heading-free long blocks

Both modes fall back to fast regex splitting if the model is unavailable or fails.

Supported file formats:
  .txt  -> Apple Notes (iPhone share), any plain text dump
  .md   -> Apple Notes (macOS Tahoe+), Obsidian, Bear, Notion
"""
import re
from pathlib import Path
from typing import Optional


# ── Tunable constants ─────────────────────────────────────────────────────────

# Boundary-detection mode: max chars per AI batch.
# 3 000 chars in → ~3 000 chars + markers out → ~750 tokens output.
# Well within max_new_tokens=2048 passed to the generate call.
_BATCH_CHAOTIC = 3_000

# Structure-extraction mode: sections longer than this are checked for
# sub-splits (the AI asks "is this really one note or should I divide it?")
_LONG_SECTION_THRESHOLD = 8_000

# A rough block shorter than this is skipped (avoids blank/whitespace-only sections)
_MIN_STRUCTURAL_NOTE = 10

# A note CAN be this long — we never truncate notes, only batches
_MAX_NOTE_SIZE = 15_000   # safety cap on a single note in the vector store


# ── Content-type auto-detection ───────────────────────────────────────────────

# Patterns that signal structured / long-form content
_HEADING_RE = re.compile(
    r"^(?:"
    r"#{1,4}\s"                     # Markdown heading: # ## ### ####
    r"|(?:\d+[\.\)]\s)"             # Numbered: 1. / 1) at line start
    r"|(?:[A-Z][A-Z\s]{3,}:?\s*$)" # ALL-CAPS HEADER
    r")",
    re.MULTILINE,
)


def _detect_mode(content: str) -> str:
    """
    Returns 'structured' or 'chaotic' based on content heuristics.

    Structured signals (any 2 of):
      - Has 2+ markdown headings or numbered-section lines
      - Average paragraph (blank-line-delimited block) is > 300 chars
      - Average line length > 60 chars  (prose text, not scattered phrases)
    """
    lines = [l for l in content.splitlines() if l.strip()]
    if not lines:
        return "chaotic"

    heading_count = len(_HEADING_RE.findall(content))
    avg_line_len = sum(len(l) for l in lines) / len(lines)

    blocks = [b.strip() for b in re.split(r"\n\s*\n", content) if b.strip()]
    avg_block_len = sum(len(b) for b in blocks) / max(len(blocks), 1)

    score = 0
    if heading_count >= 2:
        score += 2   # strong signal
    if avg_block_len > 300:
        score += 1
    if avg_line_len > 60:
        score += 1

    return "structured" if score >= 2 else "chaotic"


# ── Prompt templates ──────────────────────────────────────────────────────────

# Used in BOUNDARY-DETECTION mode for chaotic personal notes
_BOUNDARY_PROMPT = """\
Below is a raw dump of PERSONAL NOTES written hastily with no formatting.
Entries may run together on consecutive lines with no separator between them.

Insert the marker <<<NOTE>>> on its own line at EVERY boundary between different notes.
Output ONLY the original text with <<<NOTE>>> markers added. Change nothing else.

What counts as a separate note:
- A single word, name, or term  ("dentist", "Python", "Inception")
- A short task or reminder      ("call Sarah", "buy milk", "fix login bug")
- A date/meeting entry          ("Friday 3pm with Tom", "dentist Feb 20")
- A list that belongs together  (a shopping list = ONE note, even multiple lines)
- A multi-line thought that is clearly ONE topic = ONE note (keep it together)

What is NOT a note boundary:
- Paragraphs that continue the same thought — keep them in ONE note
- Bullet points belonging to the preceding entry

Example input:
call dentist
buy milk eggs bread
Python
meeting friday 3pm with sarah re budget
spent whole morning debugging the login flow, finally fixed it

Example output:
call dentist
<<<NOTE>>>
buy milk eggs bread
<<<NOTE>>>
Python
<<<NOTE>>>
meeting friday 3pm with sarah re budget
<<<NOTE>>>
spent whole morning debugging the login flow, finally fixed it

RAW NOTES:
{text}
"""

# Used in STRUCTURE-EXTRACTION mode for long technical/educational content
_SECTION_CHECK_PROMPT = """\
Below is a long block of technical or educational notes.
Decide whether it should be split into multiple notes or kept as one note.

Rules:
- If the block covers a SINGLE topic or concept: output the word SINGLE
- If the block clearly contains 2 or more DISTINCT topics/sections: output SPLIT
  followed by a <<<NOTE>>> marker exactly where each new section begins

Output format:
  SINGLE                          ← if it is one coherent note
  SPLIT<newline>text...<<<NOTE>>>text...   ← if it should be divided

Block:
{text}
"""

_NOTE_MARKER = re.compile(r"<<<\s*NOTE\s*>>>", re.IGNORECASE)


# ── STRUCTURE-EXTRACTION mode ─────────────────────────────────────────────────

def _split_by_structure(content: str, filename: str, model_generate) -> list:
    """
    Split long-form structured content (headings, numbered sections).

    Steps:
    1. Split on explicit structural markers (headings / numbered sections)
    2. Pre-heading preamble becomes its own note if substantial
    3. Sections longer than _LONG_SECTION_THRESHOLD are checked by AI for
       further splitting — but only if no sub-headings are found
    4. Returns list of note dicts — no artificial size cap on individual notes
    """
    # Find all heading positions
    heading_matches = list(_HEADING_RE.finditer(content))

    if heading_matches:
        sections = []
        # Content before the first heading
        pre = content[:heading_matches[0].start()].strip()
        if len(pre) >= _MIN_STRUCTURAL_NOTE:
            sections.append(pre)
        # Each heading → end of its section
        for i, m in enumerate(heading_matches):
            end = heading_matches[i + 1].start() if i + 1 < len(heading_matches) else len(content)
            section = content[m.start():end].strip()
            if len(section) >= _MIN_STRUCTURAL_NOTE:
                sections.append(section)
    else:
        # No headings: split on double blank lines, keep large chunks whole
        sections = [b.strip() for b in re.split(r"\n\s*\n", content) if len(b.strip()) >= _MIN_STRUCTURAL_NOTE]
        if not sections:
            sections = [content.strip()]

    notes = []
    for i, section in enumerate(sections):
        if len(section) > _LONG_SECTION_THRESHOLD and model_generate is not None:
            # Only ask AI to sub-split if no sub-headings inside the section
            has_sub_heading = bool(_HEADING_RE.search(section[50:]))  # skip first line
            if not has_sub_heading:
                sub = _ai_check_long_section(section, filename, i, model_generate)
                notes.extend(sub)
                continue
        note = _make_note_dict(section, filename, i)
        if note:
            notes.append(note)
    return notes


def _ai_check_long_section(section: str, filename: str, idx: int, model_generate) -> list:
    """
    Ask Gemma 4 whether a heading-free long block is ONE note or should be split.
    Returns list of note dicts.
    """
    # Only send first 6000 chars to stay within context budget
    truncated = section[:6000]
    try:
        raw = model_generate(
            [
                {
                    "role": "system",
                    "content": (
                        "You are a note organizer. Decide if a text block is one note or "
                        "multiple notes. Reply with 'SINGLE' or 'SPLIT' followed by the "
                        "text with <<<NOTE>>> markers. Output nothing else."
                    ),
                },
                {"role": "user", "content": _SECTION_CHECK_PROMPT.format(text=truncated)},
            ],
            max_new_tokens=min(len(truncated) // 2 + 512, 2048),
        )
        try:
            import model_manager as _mm
            raw = _mm.strip_tool_tokens(raw)
        except Exception:
            pass

        raw = raw.strip()
        if raw.upper().startswith("SINGLE") or not _NOTE_MARKER.search(raw):
            # Keep as one note (use full section, not truncated)
            note = _make_note_dict(section, filename, idx)
            return [note] if note else []

        # SPLIT path: parse the marked output
        # Remove the "SPLIT" prefix if present
        text_part = re.sub(r"^SPLIT\s*\n?", "", raw, flags=re.IGNORECASE).strip()
        parts = [p.strip() for p in _NOTE_MARKER.split(text_part) if p.strip()]
        notes = []
        for i, part in enumerate(parts):
            note = _make_note_dict(part, filename, idx * 100 + i)
            if note:
                notes.append(note)
        return notes if notes else [_make_note_dict(section, filename, idx)]

    except Exception as e:
        print(f"Section check AI call failed ({e}), keeping as single note")
        note = _make_note_dict(section, filename, idx)
        return [note] if note else []


# ── BOUNDARY-DETECTION mode ───────────────────────────────────────────────────

def _split_by_boundaries(content: str, filename: str, model_generate) -> list:
    """
    AI-powered boundary detection for chaotic, unstructured personal notes.

    Strategy:
    1. Rough-split on blank lines → natural paragraph/entry "blocks"
    2. Group consecutive blocks into batches of ≤ _BATCH_CHAOTIC chars,
       always cutting at a block boundary (never mid-paragraph)
    3. Add ONE overlap block between batches so cross-boundary notes aren't split
    4. Send each batch to the model; model inserts <<<NOTE>>> markers
    5. Fall back to parse_txt_multi() for any failing batch
    """
    # Step 1: rough blocks
    rough_blocks = [b.strip() for b in re.split(r"\n\s*\n", content) if b.strip()]
    if not rough_blocks:
        return []

    # Step 2 & 3: build overlapping batches
    batches: list[list[str]] = []   # each element = list of block strings
    current: list[str] = []
    current_len = 0

    for block in rough_blocks:
        blen = len(block)
        # If a SINGLE block exceeds the batch limit, treat it as its own batch
        if blen > _BATCH_CHAOTIC:
            if current:
                batches.append(current)
                current, current_len = [], 0
            batches.append([block])
            continue

        if current_len + blen > _BATCH_CHAOTIC and current:
            batches.append(current)
            # Overlap: carry last block into next batch as context
            current = [current[-1], block]
            current_len = len(current[-2]) + blen + 2
        else:
            current.append(block)
            current_len += blen + 2

    if current:
        batches.append(current)

    all_notes: list[dict] = []
    seen_texts: set[str] = set()   # de-dup overlap blocks

    for batch_idx, batch_blocks in enumerate(batches):
        batch_text = "\n\n".join(batch_blocks)
        try:
            raw = model_generate(
                [
                    {
                        "role": "system",
                        "content": (
                            "You are a note boundary detector. "
                            "Insert <<<NOTE>>> markers where one note ends and the next begins. "
                            "Same-topic multi-paragraph content stays as ONE note. "
                            "Output ONLY the annotated text — no explanations or extra text."
                        ),
                    },
                    {"role": "user", "content": _BOUNDARY_PROMPT.format(text=batch_text)},
                ],
                max_new_tokens=2048,
            )
            try:
                import model_manager as _mm
                raw = _mm.strip_tool_tokens(raw)
            except Exception:
                pass

            # Strip known model preamble lines
            raw = _strip_preamble(raw)

            parts = [p.strip() for p in _NOTE_MARKER.split(raw) if p.strip()]
            if not parts:
                raise ValueError("Model returned no usable content")

            for i, part in enumerate(parts):
                key = hash(part.strip())
                if key in seen_texts:
                    continue   # skip overlap duplicate
                seen_texts.add(key)
                note = _make_note_dict(part, filename, batch_idx * 200 + i)
                if note:
                    all_notes.append(note)

        except Exception as e:
            print(f"Boundary split batch {batch_idx} failed ({e}), using regex fallback")
            for block in batch_blocks:
                key = hash(block.strip())
                if key in seen_texts:
                    continue
                seen_texts.add(key)
                note = _make_note_dict(block, filename, batch_idx * 200 + len(all_notes))
                if note:
                    all_notes.append(note)

    return all_notes if all_notes else parse_txt_multi(content, filename)


def _strip_preamble(raw: str) -> str:
    """Remove leading explanation lines the model sometimes emits."""
    lines = raw.splitlines()
    clean = []
    for line in lines:
        low = line.strip().lower()
        # Skip lines that are clearly meta-commentary
        if low in ("output:", "result:", "notes:", "here are the notes:", "annotated text:"):
            continue
        if (low.startswith(("here ", "below ", "i've ", "i have ")) and
                (":" in low or "note" in low) and len(low) < 100):
            continue
        clean.append(line)
    return "\n".join(clean)


# ── Public entry point ────────────────────────────────────────────────────────

def smart_split_with_model(content: str, model_generate, filename: str = "") -> list:
    """
    Split a raw text file into individual notes using Gemma 4.

    Auto-selects between two strategies:
      - BOUNDARY-DETECTION: chaotic personal notes (calls, tasks, one-liners)
      - STRUCTURE-EXTRACTION: long-form content with headings / sections

    Falls back to parse_txt_multi() if the model is unavailable or all batches fail.
    Note size is NOT artificially capped — a chapter can be 8 000+ chars.
    """
    content = content.strip()
    if not content:
        return []

    mode = _detect_mode(content)
    print(f"  Note splitting mode: {mode} (file: {filename or 'unknown'})")

    if mode == "structured":
        notes = _split_by_structure(content, filename, model_generate)
    else:
        notes = _split_by_boundaries(content, filename, model_generate)

    return notes if notes else parse_txt_multi(content, filename)


# ── Plain text (.txt) — fast regex fallback ───────────────────────────────────

def _make_note_dict(chunk: str, filename: str, index: int = 0) -> Optional[dict]:
    """Turn a text chunk into a note dict. Accepts single-word entries (min 2 chars)."""
    chunk = chunk.strip()
    if not chunk or len(chunk) < 2:
        return None

    # Truncate only if absurdly long (safety cap — shouldn't normally trigger)
    if len(chunk) > _MAX_NOTE_SIZE:
        chunk = chunk[:_MAX_NOTE_SIZE] + "\n[... truncated]"

    lines = chunk.splitlines()
    content_title = ""
    body_start = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped:
            # Strip markdown heading markers (#, ##, ###) from the title
            content_title = re.sub(r"^#{1,6}\s*", "", stripped)[:120]
            body_start = i + 1
            break

    title = content_title or f"Note {index + 1}"
    body = "\n".join(lines[body_start:]).strip()
    full_text = f"{title}\n\n{body}" if body else title

    return {
        "title": title,
        "body": body,
        "raw": full_text,
        "source": "apple_notes_txt",
        "filename": filename,
        "attachments": [],
    }


def parse_txt_multi(content: str, filename: str = "") -> list:
    """
    Regex-based multi-note splitter. Fast fallback when the model is unavailable.

    Priority:
    1. Explicit separator lines (---, ===, ***, ###)
    2. Triple blank lines
    3. Double blank lines
    """
    content = content.strip()
    if not content:
        return []

    SEP = re.compile(r"^\s*(?:-{3,}|={3,}|\*{3,}|#{3,}|_{3,}|~{3,})\s*$", re.MULTILINE)
    if SEP.search(content):
        chunks = SEP.split(content)
    else:
        chunks = re.split(r"\n{3,}", content)
        if len(chunks) <= 1:
            chunks = re.split(r"\n\n", content)

    notes = [_make_note_dict(c, filename, i) for i, c in enumerate(chunks)]
    notes = [n for n in notes if n]

    if not notes:
        n = _make_note_dict(content, filename, 0)
        if n:
            notes.append(n)
    return notes


def parse_txt(content: str, filename: str = "") -> Optional[dict]:
    """Single-note parse of a .txt file (backward compat). Use parse_txt_multi for multi-note files."""
    content = content.strip()
    if not content:
        return None
    lines = content.splitlines()
    content_title = ""
    body_start = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped:
            content_title = stripped[:100]
            body_start = i + 1
            break
    stem = Path(filename).stem if filename else ""
    filename_is_title = (
        stem
        and stem.lower() not in ("untitled", "note", "unnamed", "")
        and not _looks_like_uuid(stem)
        and not _looks_like_random(stem)
        and (" " in stem or any(c.isupper() for c in stem[1:]))
    )
    if filename_is_title and not content_title:
        title = stem.replace("_", " ").replace("-", " ")
    else:
        title = content_title or stem or "Untitled"
    body = "\n".join(lines[body_start:]).strip()
    full_text = f"{title}\n\n{body}" if body else title
    return {
        "title": title, "body": body, "raw": full_text,
        "source": "apple_notes_txt", "filename": filename, "attachments": [],
    }


# ── Markdown (.md) ────────────────────────────────────────────────────────────

def parse_md(content: str, filename: str = "", attachments_dir: Optional[Path] = None) -> Optional[dict]:
    """Parse a single Markdown file as one note (headings preserved in text)."""
    content = content.strip()
    if not content:
        return None
    lines = content.splitlines()
    title = Path(filename).stem if filename else "Untitled"
    body_start = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("#"):
            title = re.sub(r"^#+\s*", "", stripped)
            body_start = i + 1
            break
        elif stripped:
            if len(stripped) < 100:
                title = stripped
                body_start = i + 1
            break
    body = "\n".join(lines[body_start:]).strip()
    attachment_refs = re.findall(r"!\[.*?\]\((Attachments/[^)]+)\)", content)
    attachment_paths = []
    if attachments_dir:
        for ref in attachment_refs:
            fname = ref.replace("Attachments/", "")
            full_path = attachments_dir / fname
            if full_path.exists():
                attachment_paths.append(str(full_path))
    clean_body = re.sub(r"!\[.*?\]\(Attachments/[^)]+\)", "[attachment]", body)
    raw = f"{title}\n\n{clean_body}" if clean_body else title
    return {
        "title": title, "body": clean_body, "raw": raw,
        "source": "apple_notes_md", "filename": filename, "attachments": attachment_paths,
    }


# ── Batch helpers ─────────────────────────────────────────────────────────────

def parse_file(path: Path, model_generate=None) -> list:
    """
    Parse a single file. AI splitting is used for .txt when model_generate is provided.
    Returns a list of note dicts.
    """
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return [{"error": str(e), "filename": path.name, "raw": ""}]

    suffix = path.suffix.lower()
    attachments_dir = path.parent / "Attachments"
    attachments_dir = attachments_dir if attachments_dir.is_dir() else None

    if suffix == ".md":
        note = parse_md(content, filename=path.name, attachments_dir=attachments_dir)
        return [note] if note else []

    # For .txt files:
    if model_generate is not None:
        # AI-powered splitting (boundary detection or structure extraction)
        return smart_split_with_model(content, model_generate, filename=path.name)

    # No model available — use structural regex split when content has headings/sections,
    # otherwise fall back to blank-line splitting
    mode = _detect_mode(content)
    if mode == "structured":
        return _split_by_structure(content, path.name, model_generate=None)
    return parse_txt_multi(content, filename=path.name)


def parse_files(paths: list, model_generate=None) -> list:
    results = []
    for p in paths:
        results.extend(parse_file(p, model_generate=model_generate))
    return results


# ── Utilities ─────────────────────────────────────────────────────────────────

def _looks_like_uuid(s: str) -> bool:
    return bool(re.match(r"^[0-9a-f\-]{32,}$", s, re.IGNORECASE))

def _looks_like_random(s: str) -> bool:
    return bool(
        re.match(r"^tmp[a-z0-9]{4,}$", s, re.IGNORECASE)
        or re.match(r"^[0-9]+$", s)
        or re.match(r"^[0-9a-f]{8,}$", s, re.IGNORECASE)
    )
