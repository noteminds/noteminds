"""Integration tests for the importers package — markdown, Keep, and zip
round-trips. Apple Notes is covered by its own tests (smart_split_with_model
requires a model), so here we just verify the .txt fallback path through the
dispatcher returns *something* when the model is unavailable.

These exercise dispatcher.parse_file end-to-end on real fixture files written
to a tmpdir — no monkey-patching needed because the importers are pure
functions over filesystem input.
"""
import json
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from importers import dispatcher


def _writefile(dir_: Path, name: str, content: str) -> Path:
    p = dir_ / name
    p.write_text(content, encoding="utf-8")
    return p


def test_markdown_obsidian_frontmatter_and_wikilinks():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        p = _writefile(td, "research.md", (
            "---\n"
            "title: Photonics research\n"
            "tags: [optics, lab]\n"
            "---\n"
            "# Photonics research\n\n"
            "See [[Wave Equation]] and [[Maxwell|the Maxwell equations]] for "
            "background.\n\n"
            "#physics #to-read\n"
        ))
        notes = dispatcher.parse_file(p)
        assert len(notes) == 1
        n = notes[0]
        assert n["source"] == "markdown"
        assert n["title"] == "Photonics research"
        assert "Wave Equation" in n["raw"]
        assert "the Maxwell equations" in n["raw"]
        # Wikilinks should be collapsed to plain text — no bracket syntax left.
        assert "[[" not in n["raw"]
        # Frontmatter + inline tags merged.
        for tag in ("optics", "lab", "physics", "to-read"):
            assert tag in n["tags"]


def test_google_keep_single_json():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        payload = {
            "title": "Groceries",
            "textContent": "milk, eggs, bread",
            "labels": [{"name": "shopping"}],
            "isTrashed": False,
        }
        p = _writefile(td, "groceries.json", json.dumps(payload))
        notes = dispatcher.parse_file(p)
        assert len(notes) == 1
        n = notes[0]
        assert n["source"] == "google_keep"
        assert n["title"] == "Groceries"
        assert "milk" in n["raw"]
        assert "shopping" in n["labels"]


def test_google_keep_list_note_format():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        payload = {
            "title": "Trip packing",
            "listContent": [
                {"text": "passport", "isChecked": True},
                {"text": "charger", "isChecked": False},
            ],
            "isTrashed": False,
        }
        p = _writefile(td, "packing.json", json.dumps(payload))
        notes = dispatcher.parse_file(p)
        assert len(notes) == 1
        n = notes[0]
        assert "[ ] charger" in n["raw"]
        assert "[x] passport" in n["raw"]


def test_google_keep_trashed_note_skipped():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        payload = {"title": "old", "textContent": "x", "isTrashed": True}
        p = _writefile(td, "trash.json", json.dumps(payload))
        notes = dispatcher.parse_file(p)
        assert notes == []


def test_zip_with_mixed_sources():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        zpath = td / "export.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr(
                "Keep/groceries.json",
                json.dumps({
                    "title": "Groceries",
                    "textContent": "milk",
                    "isTrashed": False,
                }),
            )
            zf.writestr(
                "vault/idea.md",
                "# Idea\n\nBuild a thing.\n",
            )
            # macOS metadata noise — must be skipped.
            zf.writestr("__MACOSX/._.DS_Store", "junk")
            zf.writestr("vault/._idea.md", "junk")

        notes = dispatcher.parse_file(zpath)
        sources = {n["source"] for n in notes}
        assert "google_keep" in sources
        assert "markdown" in sources
        # Metadata files must be filtered out — total should be 2 notes.
        assert len(notes) == 2


def test_unknown_extension_falls_back_to_plain_text():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        p = _writefile(td, "scratch.log", "just some plain text content here")
        notes = dispatcher.parse_file(p)
        assert len(notes) == 1
        assert "just some plain text" in notes[0]["raw"]


def test_detect_and_parse_dedupes_and_filters_errors():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        a = _writefile(td, "a.md", "# Same Title\n\nIdentical body.\n")
        b = _writefile(td, "b.md", "# Same Title\n\nIdentical body.\n")
        c = _writefile(td, "c.md", "# Different\n\nDistinct body content.\n")
        notes, errors = dispatcher.detect_and_parse([a, b, c])
        # a and b dedupe to one — total 2.
        assert len(notes) == 2
        assert errors == 0


if __name__ == "__main__":
    test_markdown_obsidian_frontmatter_and_wikilinks()
    test_google_keep_single_json()
    test_google_keep_list_note_format()
    test_google_keep_trashed_note_skipped()
    test_zip_with_mixed_sources()
    test_unknown_extension_falls_back_to_plain_text()
    test_detect_and_parse_dedupes_and_filters_errors()
    print("OK: 7/7 importer tests passed")
