"""
LLM-based reranker for note retrieval.

Chroma's first-pass cosine search is fast but lexically blind: a question
about "deadline for the Lisbon trip" pulls every travel note, not just the
one mentioning a deadline. This module asks Gemma to read the candidates
and rank them by actual relevance to the query.

Cost is roughly one extra ~300-token LLM call per retrieval, paid only on
the user-facing path (chat RAG, search_notes tool, summarize_topic). Bulk
operations (graph rebuild, related-notes panel) skip reranking — they want
broad neighborhood coverage, not query-specific precision.

The reranker is fail-soft: if the LLM output is malformed, we return the
candidates in their original cosine order so retrieval never breaks.
"""
import json
import re
import time
from pathlib import Path
from typing import Optional

import config


# Module-level toggle so callers can flip reranking off without changing
# call sites (e.g. from the Settings panel or for benchmarking).
_RERANK_ENABLED = True
_PREFS_FILE = Path(config.RERANK_PREFS_FILE)


def _load_pref() -> bool:
    try:
        if _PREFS_FILE.exists():
            data = json.loads(_PREFS_FILE.read_text(encoding="utf-8"))
            return bool(data.get("enabled", True))
    except Exception:
        pass
    return True


def _save_pref(enabled: bool) -> None:
    try:
        _PREFS_FILE.write_text(
            json.dumps({"enabled": bool(enabled)}, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


# Initialize from disk on import so the preference persists across runs.
_RERANK_ENABLED = _load_pref()


def is_enabled() -> bool:
    return _RERANK_ENABLED


def set_enabled(enabled: bool) -> None:
    global _RERANK_ENABLED
    _RERANK_ENABLED = bool(enabled)
    _save_pref(_RERANK_ENABLED)


_RERANK_PROMPT = """\
You are a relevance ranker. Score each candidate note for how directly it \
answers the query. Score range: 0 (irrelevant) to 10 (directly answers).

Rules:
- A note that merely shares a topic word but doesn't address the query gets a low score.
- A note that explicitly contains the answer or a key fact gets a high score.
- Be strict — most candidates should score below 5.

QUERY: {query}

CANDIDATES:
{candidates}

Respond with ONLY a JSON array of objects, one per candidate, in input order. \
Each object: {{"i": <index 0-based>, "s": <score 0-10>}}. No prose, no markdown.

JSON:"""


# A loose GBNF grammar that locks the model into emitting exactly the JSON
# shape we parse below. Without grammar, small models like to wrap the array
# in markdown fences or trail commentary after the close bracket.
def _build_rerank_grammar(n: int) -> str:
    # Pre-baked grammar; works for any candidate count because the array is
    # bounded by the prompt (we just allow 1..n+ objects and parse top n).
    return r"""
root ::= "[" ws object ( ws "," ws object )* ws "]"
object ::= "{" ws "\"i\"" ws ":" ws integer ws "," ws "\"s\"" ws ":" ws number ws "}"
integer ::= "-"? ("0" | [1-9] [0-9]*)
number ::= "-"? ("0" | [1-9] [0-9]*) ( "." [0-9]+ )?
ws ::= [ \t\n]*
"""


def _trim(text: str, limit: int = 280) -> str:
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _format_candidates(candidates: list[dict]) -> str:
    """Render candidates as a numbered list for the prompt."""
    lines = []
    for i, c in enumerate(candidates):
        cat = c.get("category") or "?"
        title = c.get("title") or c.get("summary") or ""
        doc = _trim(c.get("text") or c.get("document") or "")
        head = f"[{i}] ({cat})"
        if title:
            head += f" {title.strip()[:80]}"
        lines.append(f"{head}\n  {doc}")
    return "\n".join(lines)


def _parse_scores(raw: str, n: int) -> Optional[list[float]]:
    """Pull a JSON array of {i, s} objects out of raw model output.

    Returns a list of length `n` (one score per input candidate) or None on
    failure. Missing indices default to 0.
    """
    if not raw:
        return None
    # Find the first JSON array. Small models sometimes prepend text.
    start = raw.find("[")
    end = raw.rfind("]")
    if start < 0 or end <= start:
        return None
    blob = raw[start : end + 1]
    try:
        data = json.loads(blob)
    except Exception:
        # Try a forgiving sub-extract: pick the longest balanced bracket span.
        try:
            data = json.loads(re.sub(r",\s*]", "]", blob))
        except Exception:
            return None
    if not isinstance(data, list):
        return None
    scores = [0.0] * n
    for entry in data:
        if not isinstance(entry, dict):
            continue
        try:
            i = int(entry.get("i"))
            s = float(entry.get("s"))
        except (TypeError, ValueError):
            continue
        if 0 <= i < n:
            scores[i] = max(0.0, min(10.0, s))
    return scores


def rerank_notes(
    query: str,
    candidates: list[dict],
    model_generate,
    top_k: int = 5,
    min_candidates: int = 4,
) -> list[dict]:
    """
    Rerank `candidates` by relevance to `query` using the LLM and return the
    top `top_k`. Each candidate dict can carry any keys; we read `text`/
    `document`, `category`, `title`/`summary` for the prompt.

    On any failure (model error, parse error, reranker disabled), returns
    `candidates[:top_k]` so the caller never sees a broken result.

    `min_candidates`: skip the LLM call entirely if there are this few or
    fewer candidates (nothing to rerank against).
    """
    if not _RERANK_ENABLED or model_generate is None:
        return candidates[:top_k]
    n = len(candidates)
    if n <= max(top_k, min_candidates):
        return candidates[:top_k]

    rendered = _format_candidates(candidates)
    if not rendered:
        return candidates[:top_k]

    prompt = _RERANK_PROMPT.format(query=query.strip(), candidates=rendered)
    messages = [{"role": "user", "content": prompt}]

    t0 = time.monotonic()
    try:
        grammar = _build_rerank_grammar(n)
        raw = model_generate(
            messages, tools=None, images=None,
            temperature=0.0,
            # 12 tokens per item is plenty for `{"i":N,"s":N}` shape.
            max_new_tokens=min(1024, 32 + n * 16),
            grammar=grammar,
        )
    except TypeError:
        # Older model_generate signature might not accept grammar — try without.
        try:
            raw = model_generate(
                messages, tools=None, images=None,
                temperature=0.0, max_new_tokens=min(1024, 32 + n * 16),
            )
        except Exception:
            return candidates[:top_k]
    except Exception:
        return candidates[:top_k]
    dt = time.monotonic() - t0

    scores = _parse_scores(raw, n)
    if scores is None:
        print(f"[rerank] parse failed in {dt*1000:.0f}ms — falling back")
        return candidates[:top_k]

    # Stable sort: high score first, ties broken by original cosine order.
    order = sorted(range(n), key=lambda i: (-scores[i], i))
    ranked = [candidates[i] for i in order]
    # Annotate score for inspection / downstream debug.
    for i, c in enumerate(ranked):
        c = dict(c)  # don't mutate caller's dict
        c["_rerank_score"] = scores[order[i]]
        ranked[i] = c
    print(f"[rerank] {n}→{top_k} in {dt*1000:.0f}ms, "
          f"top score {scores[order[0]]:.1f}")
    return ranked[:top_k]


def candidates_from_chroma(results: dict) -> list[dict]:
    """Convert a chromadb query result dict (the shape returned by
    NoteVectorStore.search) into the candidate-list shape rerank_notes
    expects. Preserves cosine score under `_cos_score` for the fallback
    ordering and downstream UI."""
    out: list[dict] = []
    ids = (results.get("ids") or [[]])[0]
    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    dists = (results.get("distances") or [[]])[0]
    for i, doc in enumerate(docs):
        meta = metas[i] if i < len(metas) else {}
        meta = meta or {}
        out.append({
            "id": ids[i] if i < len(ids) else "",
            "text": doc,
            "category": meta.get("category", "reference"),
            "title": meta.get("source_title") or meta.get("title") or "",
            "summary": meta.get("summary", ""),
            "metadata": meta,
            "_cos_score": max(0.0, 1.0 - dists[i]) if i < len(dists) else 0.0,
        })
    return out
