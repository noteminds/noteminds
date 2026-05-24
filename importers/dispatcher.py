"""
Auto-detect import format and route to the correct parser.

Supported inputs:
  .txt  -> Apple Notes (iPhone share or Mac export) — AI-powered splitting
  .md   -> Apple Notes (Mac Tahoe+), Obsidian, Bear, Notion, Drafts
  .json -> Google Keep (single note or Takeout bundle)
  .zip  -> any of the above, packed into a zip archive

Pass model_generate to enable Gemma 4 AI-powered note splitting for .txt files.
Without it, falls back to fast regex splitting.
"""
import hashlib
import zipfile
import tempfile
from pathlib import Path
from typing import Union

from . import apple_notes, google_keep, markdown_import


def parse_file(path: Union[str, Path], model_generate=None) -> list:
    """
    Parse a single uploaded file. Returns a list of raw note dicts
    (each has at minimum 'raw', 'title', 'source' keys).

    model_generate: optional callable — enables AI note splitting for .txt files.
    """
    path = Path(path)
    suffix = path.suffix.lower()

    if suffix == ".zip":
        return parse_zip(path, model_generate=model_generate)
    if suffix == ".json":
        return google_keep.parse_file(path)
    if suffix == ".md":
        note = markdown_import.parse_file(path)
        return [note] if note else []
    if suffix == ".txt":
        return apple_notes.parse_file(path, model_generate=model_generate)

    # Fallback: try as plain text
    try:
        content = path.read_text(encoding="utf-8", errors="replace").strip()
        if content:
            if model_generate is not None:
                return apple_notes.smart_split_with_model(content, model_generate, filename=path.name)
            return [{"title": path.stem, "body": content, "raw": content,
                     "source": "text", "filename": path.name, "attachments": []}]
    except Exception:
        pass
    return []


def parse_zip(zip_path: Path, model_generate=None) -> list:
    """
    Extract a zip archive to a temp dir and parse all recognized files inside.
    Handles Google Keep Takeout zips and Apple Notes export zips.
    """
    results = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(tmp)

        for p in sorted(tmp.rglob("*")):
            if not p.is_file():
                continue
            suffix = p.suffix.lower()
            if suffix not in (".txt", ".md", ".json"):
                continue
            if p.name.startswith("._") or p.name == ".DS_Store":
                continue

            notes = parse_file(p, model_generate=model_generate)
            results.extend(notes)

    return results


def detect_and_parse(uploaded_files: list, model_generate=None) -> tuple:
    """
    Accept a list of file paths (from Gradio file upload) and parse all.

    model_generate: optional — enables AI note splitting for .txt files.
    Returns (notes: list[dict], error_count: int) — deduplicated, sorted longest-first.
    """
    all_notes = []
    for f in uploaded_files:
        all_notes.extend(parse_file(f, model_generate=model_generate))

    valid = [n for n in all_notes if n.get("raw", "").strip() and not n.get("error")]
    error_count = len(all_notes) - len(valid)

    # Deduplicate by raw content hash
    seen = set()
    deduped = []
    for note in valid:
        # SHA1, not Python's built-in hash() — the latter is salted per
        # process, so the same note imported in two batches would dedupe
        # differently every run.
        key = hashlib.sha1(
            note["raw"].strip()[:200].encode("utf-8")
        ).hexdigest()
        if key not in seen:
            seen.add(key)
            deduped.append(note)

    # Sort: longer / more content first
    deduped.sort(key=lambda n: len(n.get("raw", "")), reverse=True)

    return deduped, error_count
