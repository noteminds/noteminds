"""
ChromaDB vector store for notes and tasks.
Embeddings run on CPU with all-MiniLM-L6-v2 (80 MB, fast).
"""
import uuid
from typing import Optional

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

import config


class NoteVectorStore:
    def __init__(self, persist_dir: str = config.CHROMA_PERSIST_DIR):
        self.client = chromadb.PersistentClient(
            path=persist_dir,
            settings=Settings(anonymized_telemetry=False),
        )
        print("Loading embedding model (all-MiniLM-L6-v2)...")
        # Pin to CPU explicitly — sentence_transformers otherwise auto-selects
        # CUDA if available, which (a) competes with Gemma for VRAM and (b)
        # spins up a torch CUDA context (~300-500 MB) for a tiny 80 MB model.
        # MiniLM is fast enough on CPU that GPU offload isn't worth the cost.
        self.embedder = SentenceTransformer(config.EMBEDDING_MODEL, device="cpu")
        self.notes_col = self.client.get_or_create_collection("notes")
        self.tasks_col = self.client.get_or_create_collection("tasks")
        print(f"Vector store ready. Notes: {self.notes_col.count()}, "
              f"Tasks: {self.tasks_col.count()}")

    def _embed(self, text: str) -> list:
        return self.embedder.encode(text, normalize_embeddings=True).tolist()

    def add_note(self, note_id: str, text: str, metadata: dict):
        """Add or update a note in the vector store."""
        if not text.strip():
            return
        embedding = self._embed(text)
        try:
            self.notes_col.add(
                ids=[note_id],
                embeddings=[embedding],
                documents=[text],
                metadatas=[metadata],
            )
        except Exception:
            # Document already exists — update it
            self.notes_col.update(
                ids=[note_id],
                embeddings=[embedding],
                documents=[text],
                metadatas=[metadata],
            )

    def add_task(self, task_id: str, text: str, metadata: dict):
        embedding = self._embed(text)
        try:
            self.tasks_col.add(
                ids=[task_id],
                embeddings=[embedding],
                documents=[text],
                metadatas=[metadata],
            )
        except Exception:
            self.tasks_col.update(
                ids=[task_id],
                embeddings=[embedding],
                documents=[text],
                metadatas=[metadata],
            )

    def search(
        self,
        query: str,
        n_results: int = 5,
        category_filter: Optional[str] = None,
    ) -> dict:
        """Semantic search across notes. Returns chromadb query result dict."""
        count = self.notes_col.count()
        if count == 0:
            return {"documents": [[]], "metadatas": [[]], "distances": [[]]}

        n_results = min(n_results, count)
        where = {"category": category_filter} if category_filter else None

        return self.notes_col.query(
            query_embeddings=[self._embed(query)],
            n_results=n_results,
            where=where,
        )

    def get_all_tasks(self) -> list:
        """Return all task documents with metadata."""
        import json
        from pathlib import Path
        if Path(config.TASKS_FILE).exists():
            try:
                return json.loads(Path(config.TASKS_FILE).read_text(encoding="utf-8"))
            except Exception:
                return []
        return []

    def get_stats(self) -> dict:
        """Category counts for the dashboard."""
        results = self.notes_col.get(include=["metadatas"])
        counts: dict = {}
        for meta in results.get("metadatas", []):
            cat = meta.get("category", "unknown")
            counts[cat] = counts.get(cat, 0) + 1
        return {
            "total_notes": self.notes_col.count(),
            "total_tasks": len(self.get_all_tasks()),
            "by_category": counts,
        }

    def get_related_notes(self, text: str, n: int = 5, exclude_id: str = "") -> list:
        """
        Find notes semantically similar to text.
        Returns list of dicts: {text, category, summary, score}
        """
        count = self.notes_col.count()
        if count == 0:
            return []
        n_results = min(n + 1, count)
        results = self.notes_col.query(
            query_embeddings=[self._embed(text)],
            n_results=n_results,
        )
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]
        ids = results.get("ids", [[]])[0]

        related = []
        for doc, meta, dist, rid in zip(docs, metas, distances, ids):
            if rid == exclude_id:
                continue
            score = max(0.0, 1.0 - dist)  # cosine similarity proxy
            related.append({
                "text": doc[:200],
                "category": meta.get("category", "?"),
                "summary": meta.get("summary", doc[:80]),
                "score": round(score, 3),
            })
        return related[:n]

    def update_note(self, note_id: str,
                    text: Optional[str] = None,
                    metadata_patch: Optional[dict] = None):
        """Edit an existing note's text and/or metadata. Re-embeds if text changes."""
        existing = self.notes_col.get(ids=[note_id], include=["documents", "metadatas"])
        if not existing.get("ids"):
            raise KeyError(f"Note '{note_id}' not found")
        cur_text = existing["documents"][0]
        cur_meta = existing["metadatas"][0] or {}

        new_text = text if text is not None else cur_text
        new_meta = {**cur_meta, **(metadata_patch or {})}

        update_kwargs = {"ids": [note_id], "metadatas": [new_meta]}
        if text is not None and text != cur_text:
            update_kwargs["documents"] = [new_text]
            update_kwargs["embeddings"] = [self._embed(new_text)]
        self.notes_col.update(**update_kwargs)
        return {"id": note_id, "text": new_text, "metadata": new_meta}

    def delete_note(self, note_id: str):
        """Remove a note from the vector store."""
        self.notes_col.delete(ids=[note_id])

    def get_all_notes_with_embeddings(self) -> dict:
        """Return everything needed to build a graph: ids, docs, metas, embeddings.

        Used by graph.py — embeddings are pre-computed (L2-normalized at add_note
        time via SentenceTransformer.encode(normalize_embeddings=True)).
        """
        return self.notes_col.get(
            include=["documents", "metadatas", "embeddings"]
        )

    def load_sample_notes(self, notes: list):
        """Bulk-load pre-structured notes (from sample_notes.json) as v2 Notes."""
        from schemas import Note, make_title
        added = 0
        for note in notes:
            note_id = note.get("id", str(uuid.uuid4())[:8])
            raw = note.get("raw", "") or note.get("structured", "")
            structured = note.get("structured", raw)
            title = note.get("title") or make_title(structured, raw, note_id)
            category = note.get("category", "reference")
            if category not in config.NOTE_CATEGORIES:
                category = "reference"
            priority = note.get("priority", "medium")
            if priority not in config.PRIORITY_LEVELS:
                priority = "medium"
            model = Note(
                id=note_id,
                title=title[:80],
                raw=raw,
                structured=structured,
                category=category,
                category_source="llm",
                priority=priority,
                summary=note.get("summary", "")[:500],
                tags=note.get("tags", []) or [],
                tasks=note.get("tasks", []) or [],
                people=note.get("people", []) or [],
                dates=note.get("dates", []) or [],
                source="sample",
            )
            self.add_note(model.id, model.document_text(), model.to_chroma_metadata())
            added += 1
        print(f"Loaded {added} sample notes into vector store.")
        return added
