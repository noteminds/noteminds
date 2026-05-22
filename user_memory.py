"""
Mnemo's memory of the user.

A separate Chroma collection (`user_facts`) holds short, durable facts about
the person using NoteMinds: role, preferences, ongoing projects, constraints,
recurring people, locations. These facts are retrieved on every chat turn and
woven into Mnemo's system prompt so the assistant gradually personalizes.

Kept deliberately small: facts are < 200 chars, deduplicated by surface form,
and the model extracts only stable, profile-level statements — not ephemeral
task chatter. The store is local-only, lives in the existing chroma_db dir,
and reuses the NoteVectorStore embedder so we don't load MiniLM twice.
"""
import json
import re
import time
import uuid
from pathlib import Path
from typing import Optional

import config


# Heuristic gate: only call the LLM extractor when the user message looks
# self-referential. Skips quick action-intent turns like "list tasks" and
# search queries, where there's nothing to remember.
_SELF_REF_RE = re.compile(
    r"\b("
    r"i\s+(?:am|'m|work|live|prefer|like|love|hate|don'?t|do\s+not|"
    r"want|need|study|use|have|know|speak|run|own)|"
    r"my\s+(?:name|job|role|team|company|partner|wife|husband|kid|child|"
    r"dog|cat|goal|preference|favorite|favourite|home|city|country)|"
    r"call\s+me|"
    # Russian self-reference
    r"меня\s+зовут|я\s+(?:работаю|живу|учусь|предпочитаю|люблю|не\s+люблю|"
    r"хочу|изуч\w+|использую|знаю|говорю)|"
    r"мо[яей]\s+(?:им\w+|работ\w+|компани\w+|команд\w+|жен\w+|муж|реб\w+|"
    r"город|стран\w+|цель)"
    r")\b",
    re.IGNORECASE,
)


def looks_self_referential(text: str) -> bool:
    """Cheap gate — true when the message likely contains a fact worth saving."""
    return bool(text) and bool(_SELF_REF_RE.search(text))


_EXTRACTION_PROMPT = """\
Extract durable facts about the USER from their message. A durable fact is a \
stable preference, role, identity, ongoing project, constraint, or relationship — \
something useful to remember in future conversations.

Skip: questions, task requests, ephemeral plans ("I'm meeting Anna tomorrow"), \
emotions, opinions about external things.

Output ONE fact per line, prefixed by category (identity, preference, role, \
relationship, project, constraint, location, skill, other). No explanations, \
no markdown. If nothing durable, output exactly: NONE

USER MESSAGE:
{message}

FACTS:"""


_VALID_CATEGORIES = {
    "identity", "preference", "role", "relationship",
    "project", "constraint", "location", "skill", "other",
}


def _parse_facts(raw: str) -> list[dict]:
    """Parse LLM extraction output into [{category, text}, ...]."""
    out: list[dict] = []
    if not raw:
        return out
    stripped = raw.strip()
    if stripped.upper().startswith("NONE"):
        return out
    for line in stripped.splitlines():
        line = line.strip().lstrip("-*•").strip()
        if not line:
            continue
        # Expect "category: text" — be lenient about case + punctuation.
        m = re.match(r"^([a-zA-Zа-яА-Я]+)\s*[:\-]\s*(.+)$", line)
        if m:
            cat = m.group(1).lower()
            text = m.group(2).strip()
        else:
            cat = "other"
            text = line
        if cat not in _VALID_CATEGORIES:
            cat = "other"
        text = text.strip(' "\'')
        if len(text) < 3 or len(text) > 200:
            continue
        out.append({"category": cat, "text": text})
    return out


class UserFactsStore:
    """Small Chroma-backed store of durable facts about the user."""

    def __init__(self, chroma_client=None, embedder=None):
        """If chroma_client/embedder are supplied (from NoteVectorStore), we
        reuse them — avoids loading MiniLM a second time."""
        if chroma_client is None:
            import chromadb
            from chromadb.config import Settings
            chroma_client = chromadb.PersistentClient(
                path=config.CHROMA_PERSIST_DIR,
                settings=Settings(anonymized_telemetry=False),
            )
        self.client = chroma_client
        self._embedder = embedder
        self.col = self.client.get_or_create_collection("user_facts")
        print(f"User facts store ready. Facts: {self.col.count()}")

    def _embed(self, text: str) -> list:
        if self._embedder is None:
            from sentence_transformers import SentenceTransformer
            self._embedder = SentenceTransformer(
                config.EMBEDDING_MODEL, device="cpu",
            )
        return self._embedder.encode(text, normalize_embeddings=True).tolist()

    def add_fact(self, text: str, category: str = "other",
                 source: str = "chat") -> Optional[str]:
        """Add a fact. Deduplicates: if a near-identical fact (>0.92 cosine)
        already exists, returns its id instead of inserting a duplicate."""
        text = (text or "").strip()
        if not text:
            return None
        if len(text) > 200:
            text = text[:200]

        if self.col.count() > 0:
            try:
                hit = self.col.query(
                    query_embeddings=[self._embed(text)],
                    n_results=1,
                )
                ids = hit.get("ids", [[]])[0]
                dists = hit.get("distances", [[]])[0]
                if ids and dists and (1.0 - dists[0]) > 0.92:
                    return ids[0]
            except Exception:
                pass

        fact_id = f"f_{uuid.uuid4().hex[:10]}"
        meta = {
            "category": category if category in _VALID_CATEGORIES else "other",
            "source": source,
            "created_at": int(time.time()),
        }
        try:
            self.col.add(
                ids=[fact_id],
                embeddings=[self._embed(text)],
                documents=[text],
                metadatas=[meta],
            )
        except Exception:
            return None
        return fact_id

    def search(self, query: str, n: int = 5) -> list[dict]:
        """Top-k facts relevant to `query`. Returns [{id, text, category, score}]."""
        count = self.col.count()
        if count == 0 or not query.strip():
            return []
        n = min(n, count)
        try:
            res = self.col.query(
                query_embeddings=[self._embed(query)],
                n_results=n,
            )
        except Exception:
            return []
        ids = res.get("ids", [[]])[0]
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        dists = res.get("distances", [[]])[0]
        out = []
        for fid, doc, meta, dist in zip(ids, docs, metas, dists):
            out.append({
                "id": fid,
                "text": doc,
                "category": (meta or {}).get("category", "other"),
                "score": round(max(0.0, 1.0 - dist), 3),
            })
        return out

    def list_all(self) -> list[dict]:
        if self.col.count() == 0:
            return []
        res = self.col.get(include=["documents", "metadatas"])
        ids = res.get("ids", [])
        docs = res.get("documents", [])
        metas = res.get("metadatas", [])
        out = []
        for fid, doc, meta in zip(ids, docs, metas):
            meta = meta or {}
            out.append({
                "id": fid,
                "text": doc,
                "category": meta.get("category", "other"),
                "source": meta.get("source", ""),
                "created_at": meta.get("created_at", 0),
            })
        out.sort(key=lambda f: f.get("created_at", 0), reverse=True)
        return out

    def delete_fact(self, fact_id: str) -> bool:
        try:
            self.col.delete(ids=[fact_id])
            return True
        except Exception:
            return False

    def clear_all(self) -> int:
        n = self.col.count()
        if n == 0:
            return 0
        try:
            res = self.col.get()
            ids = res.get("ids", [])
            if ids:
                self.col.delete(ids=ids)
        except Exception:
            return 0
        return n


def extract_and_store(message: str, model_generate, store: UserFactsStore,
                      source: str = "chat") -> list[dict]:
    """Run LLM extraction over `message` and persist any durable facts.

    Returns the list of facts that were stored (or matched as duplicates).
    Safe to call fire-and-forget — all errors are swallowed.
    """
    if store is None or not message or not message.strip():
        return []
    if not looks_self_referential(message):
        return []
    try:
        messages = [{
            "role": "user",
            "content": _EXTRACTION_PROMPT.format(message=message.strip()),
        }]
        raw = model_generate(
            messages, tools=None, images=None,
            temperature=0.1, max_new_tokens=256,
        )
    except Exception:
        return []
    facts = _parse_facts(raw)
    stored: list[dict] = []
    for f in facts:
        fid = store.add_fact(f["text"], category=f["category"], source=source)
        if fid:
            stored.append({"id": fid, **f})
    return stored


def format_facts_for_prompt(facts: list[dict]) -> str:
    """Render retrieved facts as a compact block for the system prompt."""
    if not facts:
        return ""
    lines = []
    for f in facts:
        cat = f.get("category", "other")
        text = f.get("text", "").strip()
        if not text:
            continue
        lines.append(f"- ({cat}) {text}")
    if not lines:
        return ""
    return "[Known about the user]\n" + "\n".join(lines)
