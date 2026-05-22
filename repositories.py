"""
Typed persistence layer. The rest of the project should read/write notes and
edges only through these repositories — never poke ChromaDB metadata dicts or
edges.json directly. That keeps the strict schema honest.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import config
from schemas import (
    EDGES_SCHEMA_VERSION,
    GOALS_SCHEMA_VERSION,
    Edge,
    EdgesFile,
    Goal,
    GoalsFile,
    Note,
    SuppressedEdge,
    edge_key,
)


EDGES_FILE = Path(config.BASE_DIR) / "edges.json"
GOALS_FILE = Path(config.BASE_DIR) / "goals.json"


# ── Notes ─────────────────────────────────────────────────────────────────────

class NoteRepository:
    """Typed facade over NoteVectorStore. Owns the Note ↔ Chroma mapping."""

    def __init__(self, vector_store):
        self.vs = vector_store

    def save(self, note: Note) -> Note:
        note.updated_at = datetime.now(timezone.utc)
        self.vs.add_note(
            note_id=note.id,
            text=note.document_text(),
            metadata=note.to_chroma_metadata(),
        )
        return note

    def get(self, note_id: str) -> Optional[Note]:
        res = self.vs.notes_col.get(ids=[note_id], include=["documents", "metadatas"])
        ids = res.get("ids") or []
        if not ids:
            return None
        doc = (res.get("documents") or [""])[0] or ""
        meta = (res.get("metadatas") or [{}])[0] or {}
        return Note.from_chroma(note_id, doc, meta)

    def list(
        self,
        *,
        status: Optional[str] = "active",
        category: Optional[str] = None,
        include_deleted: bool = False,
    ) -> list[Note]:
        res = self.vs.notes_col.get(include=["documents", "metadatas"])
        ids = res.get("ids") or []
        docs = res.get("documents") or []
        metas = res.get("metadatas") or []
        out: list[Note] = []
        for nid, doc, meta in zip(ids, docs, metas):
            try:
                note = Note.from_chroma(nid, doc or "", meta or {})
            except Exception:
                continue
            if not include_deleted and note.status == "deleted":
                continue
            if status is not None and note.status != status:
                continue
            if category is not None and note.category != category:
                continue
            out.append(note)
        return out

    def set_status(self, note_id: str, status: str) -> Optional[Note]:
        note = self.get(note_id)
        if note is None:
            return None
        note.status = status  # validated by pydantic
        if status == "deleted":
            note.deleted_at = datetime.now(timezone.utc)
        else:
            note.deleted_at = None
        return self.save(note)

    def update_category(self, note_id: str, category: str, *, by_user: bool) -> Optional[Note]:
        note = self.get(note_id)
        if note is None:
            return None
        note.category = category
        note.category_source = "user" if by_user else "llm"
        return self.save(note)

    def hard_delete(self, note_id: str) -> None:
        """Permanent removal. Use only on records already marked `deleted`."""
        self.vs.delete_note(note_id)


# ── Edges ─────────────────────────────────────────────────────────────────────

class EdgesRepository:
    """Manual + suppressed edges, persisted as JSON next to graph.json."""

    def __init__(self, path: Path = EDGES_FILE):
        self.path = Path(path)

    def load(self) -> EdgesFile:
        if not self.path.exists():
            return EdgesFile()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return EdgesFile.model_validate(data)
        except Exception:
            return EdgesFile()

    def save(self, edges: EdgesFile) -> None:
        edges.schema_version = EDGES_SCHEMA_VERSION
        self.path.write_text(
            edges.model_dump_json(indent=2),
            encoding="utf-8",
        )

    # Mutations -----------------------------------------------------------------

    def add_manual(self, edge: Edge) -> EdgesFile:
        ef = self.load()
        key = edge_key(edge.a, edge.b, edge.kind)
        if not any(edge_key(e.a, e.b, e.kind) == key for e in ef.manual):
            ef.manual.append(edge)
            self.save(ef)
        return ef

    def remove_manual(self, a: str, b: str, kind: str) -> EdgesFile:
        ef = self.load()
        key = edge_key(a, b, kind)
        ef.manual = [e for e in ef.manual if edge_key(e.a, e.b, e.kind) != key]
        self.save(ef)
        return ef

    def suppress(self, a: str, b: str) -> EdgesFile:
        ef = self.load()
        sa, sb = sorted((a, b))
        if not any(s.a == sa and s.b == sb for s in ef.suppressed):
            ef.suppressed.append(SuppressedEdge(a=sa, b=sb))
            self.save(ef)
        return ef

    def unsuppress(self, a: str, b: str) -> EdgesFile:
        ef = self.load()
        sa, sb = sorted((a, b))
        ef.suppressed = [s for s in ef.suppressed if not (s.a == sa and s.b == sb)]
        self.save(ef)
        return ef

    # Apply overrides to a computed edge list (used by graph.py later) ----------

    def apply(self, computed_edges: list[dict]) -> list[dict]:
        """Return final edges = (computed ∪ manual) \\ suppressed.

        `computed_edges` is the legacy graph.py shape:
            {"source", "target", "weight", "kind"}.
        Manual edges merge in with weight=1.0 unless already present.
        """
        ef = self.load()
        suppressed = {tuple(sorted((s.a, s.b))) for s in ef.suppressed}

        out: list[dict] = []
        seen: set[tuple[str, str, str]] = set()
        for e in computed_edges:
            a, b = e["source"], e["target"]
            if tuple(sorted((a, b))) in suppressed:
                continue
            k = edge_key(a, b, e.get("kind", "related"))
            if k in seen:
                continue
            seen.add(k)
            out.append(e)

        for me in ef.manual:
            if tuple(sorted((me.a, me.b))) in suppressed:
                continue
            k = edge_key(me.a, me.b, me.kind)
            if k in seen:
                continue
            seen.add(k)
            out.append({
                "source": me.a,
                "target": me.b,
                "weight": 1.0,
                "kind": me.kind,
                "manual": True,
                "note": me.note or "",
            })
        return out


# ── Goals ─────────────────────────────────────────────────────────────────────

class GoalsRepository:
    """User-curated goals, persisted as JSON. Goals link to notes by id and
    show up on the graph as oversized 'star' nodes."""

    def __init__(self, path: Path = GOALS_FILE):
        self.path = Path(path)

    def load(self) -> GoalsFile:
        if not self.path.exists():
            return GoalsFile()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return GoalsFile.model_validate(data)
        except Exception:
            return GoalsFile()

    def save(self, gf: GoalsFile) -> None:
        gf.schema_version = GOALS_SCHEMA_VERSION
        self.path.write_text(
            gf.model_dump_json(indent=2),
            encoding="utf-8",
        )

    def list(self, *, status: Optional[str] = "active") -> list[Goal]:
        gf = self.load()
        if status is None:
            return list(gf.goals)
        return [g for g in gf.goals if g.status == status]

    def get(self, goal_id: str) -> Optional[Goal]:
        for g in self.load().goals:
            if g.id == goal_id:
                return g
        return None

    def create(self, title: str, description: str = "",
               linked_note_ids: Optional[list[str]] = None) -> Goal:
        goal = Goal(
            title=title.strip()[:200],
            description=description or "",
            linked_note_ids=list(linked_note_ids or []),
        )
        gf = self.load()
        gf.goals.append(goal)
        self.save(gf)
        return goal

    def update(self, goal_id: str, *,
               title: Optional[str] = None,
               description: Optional[str] = None,
               linked_note_ids: Optional[list[str]] = None,
               status: Optional[str] = None) -> Optional[Goal]:
        gf = self.load()
        for g in gf.goals:
            if g.id != goal_id:
                continue
            if title is not None:
                g.title = title.strip()[:200]
            if description is not None:
                g.description = description
            if linked_note_ids is not None:
                g.linked_note_ids = list(linked_note_ids)
            if status is not None:
                g.status = status  # validated by pydantic Literal
            g.updated_at = datetime.now(timezone.utc)
            self.save(gf)
            return g
        return None

    def delete(self, goal_id: str) -> bool:
        gf = self.load()
        before = len(gf.goals)
        gf.goals = [g for g in gf.goals if g.id != goal_id]
        if len(gf.goals) == before:
            return False
        self.save(gf)
        return True

    def link(self, goal_id: str, note_id: str) -> Optional[Goal]:
        g = self.get(goal_id)
        if g is None:
            return None
        if note_id not in g.linked_note_ids:
            return self.update(goal_id,
                               linked_note_ids=g.linked_note_ids + [note_id])
        return g

    def unlink(self, goal_id: str, note_id: str) -> Optional[Goal]:
        g = self.get(goal_id)
        if g is None:
            return None
        return self.update(goal_id,
                           linked_note_ids=[x for x in g.linked_note_ids
                                            if x != note_id])

    # Semantic auto-suggest --------------------------------------------------

    def suggest_links(self, vector_store, title: str, description: str = "",
                      n_results: int = 8) -> list[tuple[str, float]]:
        """Return [(note_id, similarity)] ranked by semantic similarity to
        title+description. Used by the create-goal dialog to pre-fill the
        multi-select with the most plausible notes."""
        query = (title + "\n" + description).strip()
        if not query:
            return []
        try:
            res = vector_store.notes_col.query(
                query_embeddings=[vector_store._embed(query)],
                n_results=max(1, n_results),
            )
        except Exception:
            return []
        ids = (res.get("ids") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        out: list[tuple[str, float]] = []
        for nid, d in zip(ids, dists):
            # cosine distance → similarity; clamp to [0,1]
            sim = max(0.0, min(1.0, 1.0 - float(d)))
            out.append((nid, sim))
        return out
