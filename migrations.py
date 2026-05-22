"""
One-shot migrations for persisted state.

Each migrator is idempotent: re-running it on already-migrated data is a no-op.
Run on app startup, or manually via `python migrations.py`.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import config
from schemas import SCHEMA_VERSION, Note, make_title


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def migrate_notes_to_v2(vector_store, *, verbose: bool = True,
                         force: bool = False) -> dict:
    """Backfill v2 fields on legacy notes:
      - schema_version, title, status, created_at, updated_at
      - category_source = "llm" (we can't recover user edits)
      - raw = structured document (best we can do without history)
      - JSON-encode tags/tasks/people/dates if they were dropped on the floor

    Idempotent: rows already at SCHEMA_VERSION are skipped.
    Returns counts {scanned, migrated, skipped, errors}.
    """
    col = vector_store.notes_col
    data = col.get(include=["documents", "metadatas"])
    ids = data.get("ids") or []
    docs = data.get("documents") or []
    metas = data.get("metadatas") or []

    scanned = migrated = skipped = errors = 0
    now_iso = _utcnow_iso()

    for nid, doc, meta in zip(ids, docs, metas):
        scanned += 1
        meta = dict(meta or {})
        try:
            if not force and int(meta.get("schema_version", 1)) >= SCHEMA_VERSION:
                skipped += 1
                continue

            doc = doc or ""
            # Best-effort backfills
            meta.setdefault("raw", doc)
            meta.setdefault("status", "active")
            meta.setdefault("category_source", "llm")
            meta.setdefault("category", "reference")
            meta.setdefault("priority", "medium")
            meta.setdefault("source", meta.get("source", "manual"))
            meta.setdefault("source_file", meta.get("source_file", ""))
            meta.setdefault("summary", meta.get("summary", "")[:500])
            meta.setdefault("created_at", meta.get("created_at") or now_iso)
            meta["updated_at"] = meta.get("updated_at") or meta["created_at"]
            meta.setdefault("deleted_at", "")
            meta.setdefault("category_suggested", "")

            # Title: prefer existing source_title; for v1 backfill use summary
            # (LLM-written, usually one sentence) before falling back to
            # first-line-of-content heuristic.
            existing = None if force else (meta.get("title") or meta.get("source_title"))
            if existing:
                title = existing
            else:
                summary = (meta.get("summary") or "").strip()
                if summary:
                    title = summary[:80]
                else:
                    title = make_title(doc, meta["raw"], nid)
            meta["title"] = title
            meta["source_title"] = title  # legacy alias kept in sync

            # JSON-encode list fields if present as bare strings/lists
            import json
            for key in ("tags", "tasks", "people", "dates"):
                val = meta.get(key, [])
                if isinstance(val, list):
                    meta[key] = json.dumps(val, ensure_ascii=False)
                elif isinstance(val, str) and val and not val.startswith("["):
                    meta[key] = json.dumps(
                        [s.strip() for s in val.split(",") if s.strip()],
                        ensure_ascii=False,
                    )
                else:
                    meta.setdefault(key, "[]")

            meta["schema_version"] = SCHEMA_VERSION

            # Validate the resulting row by round-tripping through the model
            Note.from_chroma(nid, doc, meta)

            col.update(ids=[nid], metadatas=[meta])
            migrated += 1
            if verbose:
                print(f"  migrated {nid} — '{title[:40]}'")
        except Exception as e:
            errors += 1
            if verbose:
                print(f"  ERROR on {nid}: {e}")

    summary = {"scanned": scanned, "migrated": migrated,
               "skipped": skipped, "errors": errors}
    if verbose:
        print(f"Notes migration done: {summary}")
    return summary


def run_all(vector_store, *, force: bool = False) -> dict:
    """Entry point — run every pending migration in order."""
    return {"notes_v2": migrate_notes_to_v2(vector_store, force=force)}


if __name__ == "__main__":
    import sys
    from vector_store import NoteVectorStore
    vs = NoteVectorStore()
    print(run_all(vs, force=("--force" in sys.argv)))
