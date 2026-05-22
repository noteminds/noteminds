"""
Generic Markdown importer — works for Obsidian, Bear, Notion, Drafts, etc.

Handles:
  - YAML frontmatter (Obsidian, Notion)
  - Bear tags (#tag inline and in frontmatter)
  - Notion callout blocks (:::callout ... :::)
  - Obsidian wikilinks ([[Page Name]])
  - Standard Markdown headings, lists, code blocks
"""
import re
from pathlib import Path
from typing import Optional


# ── YAML frontmatter ──────────────────────────────────────────────────────────

def _parse_frontmatter(content: str) -> tuple[dict, str]:
    """
    Extract YAML frontmatter block if present.
    Returns (metadata_dict, body_without_frontmatter).
    """
    if not content.startswith("---"):
        return {}, content

    end = content.find("\n---", 3)
    if end == -1:
        return {}, content

    fm_block = content[3:end].strip()
    body = content[end + 4:].strip()

    meta = {}
    for line in fm_block.splitlines():
        if ":" in line:
            key, _, val = line.partition(":")
            key = key.strip().lower()
            val = val.strip().strip('"').strip("'")
            if val.startswith("[") and val.endswith("]"):
                # Simple YAML list: [a, b, c]
                val = [v.strip().strip('"') for v in val[1:-1].split(",") if v.strip()]
            meta[key] = val

    return meta, body


# ── Obsidian-specific ─────────────────────────────────────────────────────────

def _resolve_wikilinks(text: str) -> str:
    """Convert [[Page Name]] and [[Page|Alias]] to plain text."""
    text = re.sub(r"\[\[([^|\]]+)\|([^\]]+)\]\]", r"\2", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    return text


def _parse_obsidian_tags(text: str) -> list:
    """Extract #tags from text (Obsidian / Bear style)."""
    return re.findall(r"(?<!\S)#([A-Za-z0-9_\-/]+)", text)


# ── Notion-specific ───────────────────────────────────────────────────────────

def _strip_notion_blocks(text: str) -> str:
    """Remove Notion-specific XML-like tags, keeping inner text."""
    text = re.sub(r":::callout\n(.*?)\n:::", lambda m: m.group(1), text, flags=re.DOTALL)
    text = re.sub(r"<columns>.*?</columns>", "", text, flags=re.DOTALL)
    text = re.sub(r"<details>\s*<summary>(.*?)</summary>(.*?)</details>",
                  lambda m: f"{m.group(1)}\n{m.group(2)}", text, flags=re.DOTALL)
    text = re.sub(r"</?column>", "", text)
    return text


# ── Bear-specific ─────────────────────────────────────────────────────────────

def _parse_bear_tags(text: str) -> tuple[list, str]:
    """
    Bear uses #tag and #nested/tag inline. Extract them and return
    (tags, text_with_tags_removed).
    Bear also puts a title at the very top without a # heading marker.
    """
    tags = re.findall(r"(?<!\S)#([A-Za-z0-9_\-/]+)(?!\S)", text)
    # Remove the tag tokens from body to avoid noise
    clean = re.sub(r"(?<!\S)#([A-Za-z0-9_\-/]+)(?!\S)", "", text).strip()
    return tags, clean


# ── Main parser ───────────────────────────────────────────────────────────────

def parse_md(content: str, filename: str = "") -> Optional[dict]:
    """
    Parse a Markdown note file from any app (Obsidian, Bear, Notion, Drafts).
    Returns a normalized note dict.
    """
    content = content.strip()
    if not content:
        return None

    # 1. Extract YAML frontmatter
    meta, body = _parse_frontmatter(content)

    # 2. Notion cleanup
    body = _strip_notion_blocks(body)

    # 3. Resolve Obsidian wikilinks
    body = _resolve_wikilinks(body)

    # 4. Extract Bear inline tags
    inline_tags, body = _parse_bear_tags(body)

    # 5. Determine title
    title = meta.get("title", "")
    if not title:
        # Try first heading
        heading_match = re.match(r"^#{1,3}\s+(.+)$", body, re.MULTILINE)
        if heading_match:
            title = heading_match.group(1).strip()
            body = body[heading_match.end():].strip()
        else:
            # First non-empty line
            for line in body.splitlines():
                if line.strip():
                    title = line.strip()[:80]
                    body = body[len(line):].strip()
                    break

    if not title:
        title = Path(filename).stem if filename else "Untitled"

    # 6. Collect tags from multiple sources
    fm_tags = meta.get("tags", meta.get("tag", []))
    if isinstance(fm_tags, str):
        fm_tags = [fm_tags]
    obsidian_tags = _parse_obsidian_tags(body)
    all_tags = list(dict.fromkeys(fm_tags + inline_tags + obsidian_tags))

    # 7. Build raw text for note_pipeline
    raw = f"{title}\n\n{body}" if body else title

    return {
        "title": title,
        "body": body,
        "raw": raw,
        "source": "markdown",
        "filename": filename,
        "tags": all_tags,
        "frontmatter": meta,
        "attachments": [],
    }


def parse_file(path: Path) -> Optional[dict]:
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return {"error": str(e), "filename": path.name, "raw": ""}
    return parse_md(content, filename=path.name)


def parse_files(paths: list) -> list:
    results = []
    for p in paths:
        note = parse_file(p)
        if note and note.get("raw"):
            results.append(note)
    return results
