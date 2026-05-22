"""
Knowledge-graph builder over ChromaDB notes.

Output schema (consumed by app.py / Cytoscape.js):
    {
      "nodes": [
        {"id": str, "label": str, "category": str, "priority": str,
         "snippet": str, "type": "note" | "concept"},
        ...
      ],
      "edges": [
        {"source": str, "target": str, "weight": float, "kind": str},
        ...
      ],
      "clusters": {category: [node_id, ...]},
      "stats": {"n_nodes": int, "n_edges": int, "build_ms": int}
    }

Edges come from cosine similarity between the L2-normalized embeddings each
note already has in ChromaDB. We keep the top-K most similar neighbors per node
above a similarity threshold (configurable). Edge weight = cosine similarity.

Result is cached to `graph.json` next to the chroma_db dir and re-used until
the user explicitly rebuilds.
"""
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np

import config
from repositories import EdgesRepository, GoalsRepository
from schemas import Note

CACHE_PATH = Path(config.BASE_DIR) / "graph.json"

# Hybrid score weights — should sum to ~1.0. Cosine dominates (it's the most
# information-dense signal), but tag overlap + category + recency disambiguate
# embeddings that are close in vector space but unrelated in practice.
W_COSINE = 0.70
W_TAGS = 0.15
W_CATEGORY = 0.10
W_RECENCY = 0.05

DEFAULT_K_PER_NODE = 4          # max edges per node, after MMR diversification
DUPLICATE_THRESHOLD = 0.90      # raw cosine sim → "near-duplicate" hint
ADAPTIVE_FLOOR = 0.35           # never go below this even if the corpus is tiny
ADAPTIVE_SIGMA = 0.5            # τ = max(FLOOR, mean + ADAPTIVE_SIGMA·std)
MMR_LAMBDA = 0.7                # 1.0 = pure relevance, 0.0 = pure diversity
RECENCY_HALFLIFE_DAYS = 30.0    # recency proximity decays with this scale


# ── Cosine similarity helpers ────────────────────────────────────────────────

def _cosine_matrix(embeddings: np.ndarray) -> np.ndarray:
    """Pairwise cosine similarity matrix. Embeddings must be L2-normalized."""
    if len(embeddings) == 0:
        return np.zeros((0, 0))
    return embeddings @ embeddings.T


# ── Hybrid score components ──────────────────────────────────────────────────

def _tag_jaccard_matrix(tag_lists: list) -> np.ndarray:
    """Pairwise Jaccard similarity over tag sets. Vectorized via multi-hot."""
    n = len(tag_lists)
    if n == 0:
        return np.zeros((0, 0), dtype=np.float32)
    vocab: dict = {}
    for tags in tag_lists:
        for t in tags:
            if t not in vocab:
                vocab[t] = len(vocab)
    if not vocab:
        return np.zeros((n, n), dtype=np.float32)
    M = np.zeros((n, len(vocab)), dtype=np.float32)
    for i, tags in enumerate(tag_lists):
        for t in tags:
            M[i, vocab[t]] = 1.0
    inter = M @ M.T
    sizes = M.sum(axis=1, keepdims=True)
    union = sizes + sizes.T - inter
    # Avoid divide-by-zero: notes with no tags get jaccard=0 (no signal)
    union[union == 0] = 1.0
    return (inter / union).astype(np.float32)


def _category_match_matrix(categories: list) -> np.ndarray:
    """1.0 where two notes share a category, else 0.0."""
    n = len(categories)
    if n == 0:
        return np.zeros((0, 0), dtype=np.float32)
    arr = np.array(categories, dtype=object)
    return (arr[:, None] == arr[None, :]).astype(np.float32)


def _recency_matrix(created_ats: list) -> np.ndarray:
    """Exp-decay proximity in time. Missing timestamps → neutral 0.5."""
    n = len(created_ats)
    if n == 0:
        return np.zeros((0, 0), dtype=np.float32)
    days = np.full(n, np.nan, dtype=np.float64)
    for i, s in enumerate(created_ats):
        if not s:
            continue
        try:
            days[i] = datetime.fromisoformat(s).timestamp() / 86400.0
        except Exception:
            continue
    out = np.zeros((n, n), dtype=np.float32)
    valid = ~np.isnan(days)
    for i in range(n):
        if not valid[i]:
            out[i, :] = 0.5
            continue
        for j in range(n):
            if not valid[j]:
                out[i, j] = 0.5
            else:
                delta = abs(days[i] - days[j])
                out[i, j] = np.exp(-delta / RECENCY_HALFLIFE_DAYS)
    return out


def _adaptive_threshold(score_matrix: np.ndarray) -> float:
    """τ = max(FLOOR, mean + σ·std) over upper triangle (excluding diagonal)."""
    n = score_matrix.shape[0]
    if n < 2:
        return ADAPTIVE_FLOOR
    iu = np.triu_indices(n, k=1)
    vals = score_matrix[iu]
    if vals.size == 0:
        return ADAPTIVE_FLOOR
    return float(max(ADAPTIVE_FLOOR, vals.mean() + ADAPTIVE_SIGMA * vals.std()))


def _mmr_select(scores_row: np.ndarray,
                cos_sim: np.ndarray,
                threshold: float,
                k: int,
                lam: float = MMR_LAMBDA) -> list:
    """Maximal Marginal Relevance: pick k neighbors that are both relevant and
    diverse w.r.t. each other. Returns sorted list of column indices.

    `scores_row` — hybrid score from one node to all others (self already 0).
    `cos_sim` — full cosine matrix used to measure neighbor-to-neighbor overlap.
    """
    candidates = [j for j in np.argsort(-scores_row)
                  if scores_row[j] >= threshold]
    if not candidates:
        return []
    selected: list = []
    while candidates and len(selected) < k:
        best_j = None
        best_mmr = -np.inf
        for j in candidates:
            if not selected:
                mmr = scores_row[j]
            else:
                max_overlap = max(cos_sim[j, s] for s in selected)
                mmr = lam * scores_row[j] - (1.0 - lam) * max_overlap
            if mmr > best_mmr:
                best_mmr = mmr
                best_j = j
        selected.append(best_j)
        candidates.remove(best_j)
    return selected


# ── Centrality (PageRank-style) ───────────────────────────────────────────────

def compute_centrality(nodes: list, edges: list,
                       damping: float = 0.85,
                       iterations: int = 30) -> dict:
    """Compute weighted PageRank over the graph and return {id: score in [0,1]}.

    Edge weight is the cosine similarity — stronger links transfer more rank.
    Output is min-max normalized so the top hub always scores 1.0 and the
    least-connected node scores 0.0 (easy to map to node size / opacity).
    """
    if not nodes:
        return {}
    ids = [n["id"] for n in nodes]
    n = len(ids)
    idx = {nid: i for i, nid in enumerate(ids)}

    # Symmetric weighted adjacency (the graph is undirected)
    W = np.zeros((n, n), dtype=np.float32)
    for e in edges:
        if e["source"] not in idx or e["target"] not in idx:
            continue
        i, j = idx[e["source"]], idx[e["target"]]
        w = float(e.get("weight", 0.5))
        W[i, j] += w
        W[j, i] += w
    # Row-normalize so each row is a transition probability
    row_sums = W.sum(axis=1, keepdims=True)
    row_sums[row_sums == 0] = 1.0
    M = W / row_sums

    # PageRank power iteration
    pr = np.full(n, 1.0 / n, dtype=np.float32)
    teleport = (1.0 - damping) / n
    for _ in range(iterations):
        pr = damping * (M.T @ pr) + teleport

    if pr.max() == pr.min():
        normalized = np.full(n, 0.5, dtype=np.float32)
    else:
        normalized = (pr - pr.min()) / (pr.max() - pr.min())
    return {nid: float(normalized[i]) for i, nid in enumerate(ids)}


# ── Graph builder ────────────────────────────────────────────────────────────

def build_graph(vector_store,
                threshold: Optional[float] = None,
                k_per_node: int = DEFAULT_K_PER_NODE,
                include_statuses: tuple = ("active",),
                edges_repo: Optional[EdgesRepository] = None,
                goals_repo: Optional[GoalsRepository] = None) -> dict:
    """Build the knowledge graph from ChromaDB notes.

    Edge scoring is a hybrid of cosine similarity, tag Jaccard, category match,
    and recency proximity. The per-node neighbor set is selected via MMR
    (relevance + diversity) and an edge is kept only if it is mutual top-K on
    both endpoints. The similarity threshold is adaptive: τ = max(FLOOR,
    mean+σ·std) over the score matrix, unless caller passes an explicit value.

    Nodes are filtered by `include_statuses` — archived/deleted are excluded by
    default. Final edges = (computed ∪ manual) \\ suppressed (from `edges_repo`).
    """
    t0 = time.time()
    data = vector_store.get_all_notes_with_embeddings()

    # Helper: ChromaDB may return numpy arrays for some fields; "value or []"
    # raises "ambiguous truth value" on ndarrays, so check None explicitly.
    def _safe_list(v):
        return [] if v is None else list(v)

    all_ids = _safe_list(data.get("ids"))
    all_docs = _safe_list(data.get("documents"))
    all_metas = _safe_list(data.get("metadatas"))
    raw_embs = data.get("embeddings")
    if raw_embs is None or len(raw_embs) == 0:
        all_embs = np.zeros((0,))
    else:
        all_embs = np.asarray(raw_embs, dtype=np.float32)

    # Filter rows by status — graph only shows what the user wants to see.
    nodes: list = []
    keep_idx: list = []
    for i, (nid, doc, meta) in enumerate(zip(all_ids, all_docs, all_metas)):
        try:
            note = Note.from_chroma(nid, doc or "", meta or {})
        except Exception:
            # Tolerant fallback for malformed legacy rows pre-migration
            meta = meta or {}
            note = None
            status = meta.get("status", "active")
            if status not in include_statuses:
                continue
            title = (meta.get("title") or meta.get("source_title")
                     or meta.get("summary") or (doc[:60] if doc else nid))
            raw_tags = meta.get("tags", [])
            if isinstance(raw_tags, str):
                try:
                    raw_tags = json.loads(raw_tags)
                except Exception:
                    raw_tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
            nodes.append({
                "id": nid,
                "label": (title[:60] + "…") if len(title) > 60 else title,
                "category": meta.get("category", "reference"),
                "priority": meta.get("priority", "medium"),
                "status": status,
                "tags": list(raw_tags or []),
                "created_at": meta.get("created_at") or meta.get("date") or "",
                "snippet": (doc or "")[:300],
                "type": "note",
            })
            keep_idx.append(i)
            continue

        if note.status not in include_statuses:
            continue
        label = note.title or note.summary[:60] or nid
        nodes.append({
            "id": note.id,
            "label": (label[:60] + "…") if len(label) > 60 else label,
            "category": note.category,
            "priority": note.priority or "medium",
            "status": note.status,
            "tags": list(note.tags or []),
            "created_at": note.created_at.isoformat() if note.created_at else "",
            "snippet": (note.structured or note.raw or "")[:300],
            "type": "note",
        })
        keep_idx.append(i)

    ids = [all_ids[i] for i in keep_idx]
    if all_embs.ndim == 2 and len(keep_idx):
        embs = all_embs[keep_idx]
    else:
        embs = np.zeros((0,))

    edges = []
    duplicate_pairs = []
    used_threshold = threshold if threshold is not None else ADAPTIVE_FLOOR
    if len(nodes) > 1 and embs.ndim == 2 and embs.shape[0] == len(nodes):
        # Component matrices: cosine drives semantic similarity, the rest
        # disambiguate "close in vector space but unrelated in practice".
        cos = _cosine_matrix(embs)
        np.fill_diagonal(cos, 0.0)
        tag_sim = _tag_jaccard_matrix([n["tags"] for n in nodes])
        cat_sim = _category_match_matrix([n["category"] for n in nodes])
        rec_sim = _recency_matrix([n["created_at"] for n in nodes])
        np.fill_diagonal(tag_sim, 0.0)
        np.fill_diagonal(cat_sim, 0.0)
        np.fill_diagonal(rec_sim, 0.0)

        hybrid = (W_COSINE * cos + W_TAGS * tag_sim
                  + W_CATEGORY * cat_sim + W_RECENCY * rec_sim)

        # Adaptive τ: lets small corpora keep weaker links and large corpora
        # auto-tighten as noise grows. Explicit `threshold` overrides.
        if threshold is None:
            used_threshold = _adaptive_threshold(hybrid)

        # MMR-diversified top-K per node — neighbors won't all be paraphrases
        # of each other. cos is used for the diversity penalty (raw semantic
        # overlap is what we want to spread out).
        neighbors = [
            set(_mmr_select(hybrid[i], cos, used_threshold, k_per_node))
            for i in range(len(nodes))
        ]

        # Mutual top-K: keep edge iff each endpoint chose the other.
        edge_keys = set()
        for i in range(len(nodes)):
            for j in neighbors[i]:
                if i not in neighbors[j]:
                    continue
                if i == j:
                    continue
                a, b = sorted((ids[i], ids[j]))
                key = (a, b)
                if key in edge_keys:
                    continue
                edge_keys.add(key)
                score = float(hybrid[i, j])
                raw_cos = float(cos[i, j])
                # "Duplicate" is a content-overlap signal — judge it on raw
                # cosine, not on the hybrid score (which is partly tags/cat).
                kind = "duplicate" if raw_cos >= DUPLICATE_THRESHOLD else "related"
                edges.append({
                    "source": a, "target": b,
                    "weight": round(score, 3),
                    "kind": kind,
                })
                if kind == "duplicate":
                    duplicate_pairs.append({"a": a, "b": b, "score": round(raw_cos, 3)})

    # Apply manual overrides + suppressed pairs from edges.json
    repo = edges_repo or EdgesRepository()
    node_ids = {n["id"] for n in nodes}
    edges = repo.apply(edges)
    # drop edges to nodes that aren't in the visible set (e.g. archived endpoints)
    edges = [e for e in edges if e["source"] in node_ids and e["target"] in node_ids]

    # duplicate_pairs should also reflect suppression
    suppressed_pairs = {tuple(sorted((s.a, s.b))) for s in repo.load().suppressed}
    duplicate_pairs = [
        d for d in duplicate_pairs
        if tuple(sorted((d["a"], d["b"]))) not in suppressed_pairs
    ]

    clusters: dict = {}
    for n in nodes:
        clusters.setdefault(n["category"], []).append(n["id"])

    # PageRank-style centrality so the UI can size/glow "hub" notes
    centrality = compute_centrality(nodes, edges)
    for n in nodes:
        n["centrality"] = round(centrality.get(n["id"], 0.0), 3)

    # ── Goals overlay ────────────────────────────────────────────────────────
    # User-curated goals live in goals.json. They become oversized graph nodes
    # with edges to their linked notes (kind='goal'). Skipped silently if the
    # repo is empty — graph still works for users who never create goals.
    g_repo = goals_repo or GoalsRepository()
    try:
        active_goals = g_repo.list(status="active")
    except Exception:
        active_goals = []
    if active_goals:
        existing_ids = {n["id"] for n in nodes}
        for goal in active_goals:
            nodes.append({
                "id": goal.id,
                "label": (goal.title[:60] + "…") if len(goal.title) > 60
                         else goal.title,
                "category": "goal",
                "priority": "high",
                "status": "active",
                "tags": [],
                "created_at": goal.created_at.isoformat(),
                "snippet": (goal.description or "")[:300],
                "type": "goal",
                "centrality": 1.0,
            })
            clusters.setdefault("goal", []).append(goal.id)
            for nid in goal.linked_note_ids:
                if nid in existing_ids:
                    edges.append({
                        "source": goal.id,
                        "target": nid,
                        "weight": 1.0,
                        "kind": "goal",
                    })

    graph = {
        "nodes": nodes,
        "edges": edges,
        "clusters": clusters,
        "duplicates": duplicate_pairs,
        "stats": {
            "n_nodes": len(nodes),
            "n_edges": len(edges),
            "n_clusters": len(clusters),
            "n_duplicate_pairs": len(duplicate_pairs),
            "build_ms": int((time.time() - t0) * 1000),
            "threshold": round(used_threshold, 3),
            "threshold_adaptive": threshold is None,
            "k_per_node": k_per_node,
            "weights": {
                "cosine": W_COSINE, "tags": W_TAGS,
                "category": W_CATEGORY, "recency": W_RECENCY,
            },
        },
    }
    return graph


# ── Cache I/O ────────────────────────────────────────────────────────────────

def save_cache(graph: dict, path: Optional[Path] = None):
    out = path or CACHE_PATH
    out.write_text(json.dumps(graph, ensure_ascii=False), encoding="utf-8")


def load_cache(path: Optional[Path] = None) -> Optional[dict]:
    src = path or CACHE_PATH
    if not src.exists():
        return None
    try:
        return json.loads(src.read_text(encoding="utf-8"))
    except Exception:
        return None


# ── Incremental update (Phase: live Related-pane for new notes) ──────────────

def add_note_to_graph(node_id: str,
                      vector_store,
                      k_per_node: int = DEFAULT_K_PER_NODE,
                      persist: bool = True,
                      edges_repo: Optional[EdgesRepository] = None,
                      path: Optional[Path] = None) -> Optional[dict]:
    """Patch graph.json with edges for a single newly-added (or re-added) note.

    Returns the updated graph dict, or None if the cache doesn't exist yet
    (caller should run build_graph() first) or the note can't be loaded.

    Cost is O(n) per call (one row of the score matrix against existing
    embeddings) — fine for interactive single-note adds. Bulk paths should
    skip this and run a full rebuild instead.

    Centrality is *not* recomputed on insert — keeping it accurate would cost
    O(n²·iter) and the visual impact of one new node on PageRank is small. We
    seed the new node's centrality from the mean of its neighbours' so it
    doesn't appear stranded at size 0 in the canvas.
    """
    cache = load_cache(path)
    if cache is None:
        return None

    try:
        got = vector_store.notes_col.get(
            ids=[node_id],
            include=["documents", "metadatas", "embeddings"],
        )
    except Exception:
        return None
    if not got.get("ids"):
        return None

    raw_doc = (got.get("documents") or [""])[0] or ""
    new_meta = (got.get("metadatas") or [{}])[0] or {}
    new_emb_raw = got.get("embeddings")
    if new_emb_raw is None or len(new_emb_raw) == 0:
        return None
    new_emb = np.asarray(new_emb_raw[0], dtype=np.float32)

    # Parse the new note's metadata into the same node shape build_graph uses.
    try:
        new_note = Note.from_chroma(node_id, raw_doc, new_meta)
        new_node = {
            "id": new_note.id,
            "label": ((new_note.title or new_note.summary[:60] or node_id)[:60]
                      + ("…" if len(new_note.title or new_note.summary[:60]
                                     or node_id) > 60 else "")),
            "category": new_note.category,
            "priority": new_note.priority or "medium",
            "status": new_note.status,
            "tags": list(new_note.tags or []),
            "created_at": (new_note.created_at.isoformat()
                           if new_note.created_at else ""),
            "snippet": (new_note.structured or new_note.raw or "")[:300],
            "type": "note",
        }
        new_status = new_note.status
    except Exception:
        raw_tags = new_meta.get("tags", [])
        if isinstance(raw_tags, str):
            try:
                raw_tags = json.loads(raw_tags)
            except Exception:
                raw_tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
        title = (new_meta.get("title") or new_meta.get("source_title")
                 or new_meta.get("summary") or (raw_doc[:60] if raw_doc else node_id))
        new_status = new_meta.get("status", "active")
        new_node = {
            "id": node_id,
            "label": (title[:60] + "…") if len(title) > 60 else title,
            "category": new_meta.get("category", "reference"),
            "priority": new_meta.get("priority", "medium"),
            "status": new_status,
            "tags": list(raw_tags or []),
            "created_at": (new_meta.get("created_at")
                           or new_meta.get("date") or ""),
            "snippet": (raw_doc or "")[:300],
            "type": "note",
        }

    if new_status != "active":
        # Archived/deleted notes shouldn't appear in the live graph.
        return cache

    # ── Fetch all currently-graphed notes (active only) + their embeddings ──
    try:
        all_data = vector_store.get_all_notes_with_embeddings()
    except Exception:
        return cache
    all_ids = list(all_data.get("ids") or [])
    all_metas = list(all_data.get("metadatas") or [])
    raw_embs = all_data.get("embeddings")
    if raw_embs is None or len(raw_embs) == 0:
        return cache
    embs_arr = np.asarray(raw_embs, dtype=np.float32)
    if embs_arr.ndim != 2:
        return cache

    other_idx: list = []
    other_meta: list = []
    for i, (nid, meta) in enumerate(zip(all_ids, all_metas)):
        if nid == node_id:
            continue
        meta = meta or {}
        if meta.get("status", "active") != "active":
            continue
        other_idx.append(i)
        other_meta.append(meta)
    if not other_idx:
        # First note in the graph — nothing to connect to.
        _splice_node(cache, new_node, [], new_centrality=0.5)
        if persist:
            save_cache(cache, path)
        return cache

    other_embs = embs_arr[other_idx]
    other_ids = [all_ids[i] for i in other_idx]

    # Score row: cosine + tag jaccard + category + recency (same weights as
    # build_graph).
    cos_row = (other_embs @ new_emb).astype(np.float32)
    np.clip(cos_row, 0.0, 1.0, out=cos_row)

    # Tag jaccard for one vs many
    new_tags = set(new_node["tags"] or [])
    tag_row = np.zeros(len(other_idx), dtype=np.float32)
    for k, meta in enumerate(other_meta):
        raw = meta.get("tags", [])
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                raw = [t.strip() for t in raw.split(",") if t.strip()]
        other_tags = set(raw or [])
        union = new_tags | other_tags
        if not union:
            tag_row[k] = 0.0
        else:
            tag_row[k] = len(new_tags & other_tags) / len(union)

    cat_row = np.array(
        [1.0 if (m.get("category") or "") == new_node["category"] else 0.0
         for m in other_meta], dtype=np.float32,
    )

    # Recency
    def _to_days(s: str):
        if not s:
            return None
        try:
            return datetime.fromisoformat(s).timestamp() / 86400.0
        except Exception:
            return None
    new_days = _to_days(new_node["created_at"])
    rec_row = np.full(len(other_idx), 0.5, dtype=np.float32)
    if new_days is not None:
        for k, meta in enumerate(other_meta):
            od = _to_days(meta.get("created_at") or meta.get("date") or "")
            if od is None:
                continue
            rec_row[k] = float(
                np.exp(-abs(new_days - od) / RECENCY_HALFLIFE_DAYS)
            )

    hybrid_row = (W_COSINE * cos_row + W_TAGS * tag_row
                  + W_CATEGORY * cat_row + W_RECENCY * rec_row)

    threshold = float(cache.get("stats", {}).get("threshold") or ADAPTIVE_FLOOR)

    # MMR over the candidate row using cosine for diversity.
    # _mmr_select expects a square cos matrix indexed the same way as scores;
    # since we only pick neighbours of the new note (not neighbours of
    # neighbours), the diversity term needs other-to-other cosines.
    if len(other_idx) > 1:
        other_cos = (other_embs @ other_embs.T).astype(np.float32)
        np.fill_diagonal(other_cos, 0.0)
    else:
        other_cos = np.zeros((1, 1), dtype=np.float32)
    picked = _mmr_select(hybrid_row, other_cos, threshold, k_per_node)

    # Build new edge records (sorted ids canonical form).
    new_edges = []
    chosen_neighbour_ids = []
    for k in picked:
        other_id = other_ids[k]
        score = float(hybrid_row[k])
        kind = ("duplicate" if float(cos_row[k]) >= DUPLICATE_THRESHOLD
                else "related")
        a, b = sorted((node_id, other_id))
        new_edges.append({
            "source": a, "target": b,
            "weight": round(score, 3),
            "kind": kind,
        })
        chosen_neighbour_ids.append(other_id)

    # Apply manual overrides + suppression to the new edges only.
    repo = edges_repo or EdgesRepository()
    new_edges = repo.apply(new_edges)
    # Filter against currently-known visible nodes (existing + the new one).
    visible = {n["id"] for n in cache.get("nodes", [])} | {node_id}
    new_edges = [e for e in new_edges
                 if e["source"] in visible and e["target"] in visible]

    # Compute a sensible centrality seed for the new node so it doesn't
    # render at size-zero. Average of neighbour centralities, fallback 0.5.
    cent_lookup = {n["id"]: n.get("centrality", 0.0)
                   for n in cache.get("nodes", [])}
    if chosen_neighbour_ids:
        seed = float(np.mean(
            [cent_lookup.get(nid, 0.5) for nid in chosen_neighbour_ids]
        ))
    else:
        seed = 0.5
    _splice_node(cache, new_node, new_edges, new_centrality=round(seed, 3),
                 k_per_node=k_per_node)

    if persist:
        save_cache(cache, path)
    return cache


def remove_note_from_graph(node_id: str, persist: bool = True,
                           path: Optional[Path] = None) -> Optional[dict]:
    """Drop a note from graph.json: removes the node, any edges that touch it,
    and any cluster membership. Returns the updated graph dict, or None when
    the cache is missing. Safe no-op if `node_id` isn't present."""
    cache = load_cache(path)
    if cache is None:
        return None

    nodes = cache.setdefault("nodes", [])
    before = len(nodes)
    nodes[:] = [n for n in nodes if n.get("id") != node_id]
    if len(nodes) == before:
        # Node wasn't in the graph (already removed, or never indexed).
        return cache

    edges = cache.setdefault("edges", [])
    edges[:] = [e for e in edges
                if e.get("source") != node_id and e.get("target") != node_id]

    clusters = cache.setdefault("clusters", {})
    for cat, members in list(clusters.items()):
        if node_id in members:
            clusters[cat] = [x for x in members if x != node_id]
            if not clusters[cat]:
                clusters.pop(cat, None)

    duplicates = cache.get("duplicates") or []
    cache["duplicates"] = [
        d for d in duplicates
        if d.get("a") != node_id and d.get("b") != node_id
    ]

    stats = cache.setdefault("stats", {})
    stats["n_nodes"] = len(nodes)
    stats["n_edges"] = len(edges)
    stats["n_clusters"] = len(clusters)
    stats["last_incremental_at"] = datetime.utcnow().isoformat(timespec="seconds")

    if persist:
        save_cache(cache, path)
    return cache


def _splice_node(graph: dict, new_node: dict, new_edges: list,
                 new_centrality: float, k_per_node: int = DEFAULT_K_PER_NODE):
    """Merge a new node + its edges into the cached graph in place.

    - Replaces any existing entry with the same id (idempotent for re-adds).
    - Drops existing edges that referenced the old version of the node.
    - For each neighbour, enforces a soft degree cap: if adding the new edge
      pushes its degree past k_per_node, evict that neighbour's weakest
      existing edge (cheap, keeps per-node fan-out bounded).
    - Updates clusters + stats counts.
    """
    nid = new_node["id"]
    nodes = graph.setdefault("nodes", [])
    edges = graph.setdefault("edges", [])
    clusters = graph.setdefault("clusters", {})

    # Drop old version of the node from nodes + clusters.
    old_node = None
    for i, n in enumerate(nodes):
        if n["id"] == nid:
            old_node = nodes.pop(i)
            break
    if old_node is not None:
        old_cat = old_node.get("category")
        if old_cat and old_cat in clusters:
            clusters[old_cat] = [x for x in clusters[old_cat] if x != nid]
            if not clusters[old_cat]:
                clusters.pop(old_cat, None)

    # Drop existing edges that touched the old node.
    edges[:] = [e for e in edges
                if e["source"] != nid and e["target"] != nid]

    new_node = dict(new_node)
    new_node["centrality"] = new_centrality
    nodes.append(new_node)
    clusters.setdefault(new_node["category"], []).append(nid)

    # Enforce degree cap on neighbours: count their existing degree, and if
    # adding our edge would push past k_per_node, evict their weakest edge.
    degree: dict = {}
    edge_index_by_node: dict = {}
    for idx, e in enumerate(edges):
        for endpoint in (e["source"], e["target"]):
            degree[endpoint] = degree.get(endpoint, 0) + 1
            edge_index_by_node.setdefault(endpoint, []).append(idx)

    to_drop: set = set()
    for new_e in new_edges:
        for endpoint in (new_e["source"], new_e["target"]):
            if endpoint == nid:
                continue
            if degree.get(endpoint, 0) < k_per_node:
                continue
            # Find this neighbour's weakest existing edge (skip already-dropped).
            candidates = [
                (edges[i].get("weight", 0.0), i)
                for i in edge_index_by_node.get(endpoint, [])
                if i not in to_drop
            ]
            if not candidates:
                continue
            candidates.sort()
            _, victim_idx = candidates[0]
            # Only evict if the new edge is stronger — otherwise let the new
            # edge fight for the cap on its own merits next rebuild.
            if new_e.get("weight", 0.0) <= edges[victim_idx].get("weight", 0.0):
                continue
            to_drop.add(victim_idx)
            # Decrement the victim's endpoints' degree counters.
            v = edges[victim_idx]
            degree[v["source"]] = max(0, degree.get(v["source"], 0) - 1)
            degree[v["target"]] = max(0, degree.get(v["target"], 0) - 1)
    if to_drop:
        edges[:] = [e for i, e in enumerate(edges) if i not in to_drop]
    edges.extend(new_edges)

    # Update stats counters.
    stats = graph.setdefault("stats", {})
    stats["n_nodes"] = len(nodes)
    stats["n_edges"] = len(edges)
    stats["n_clusters"] = len(clusters)
    stats["last_incremental_at"] = datetime.utcnow().isoformat(timespec="seconds")


# ── Pathfinding (Phase 6 — used by the UI) ───────────────────────────────────

def shortest_path(graph: dict, src_id: str, dst_id: str) -> list:
    """BFS over the graph's edges. Returns a list of node ids from src to dst,
    or [] if no path exists. Edges are treated as undirected."""
    if src_id == dst_id:
        return [src_id]
    adj: dict = {}
    for e in graph.get("edges", []):
        adj.setdefault(e["source"], []).append(e["target"])
        adj.setdefault(e["target"], []).append(e["source"])
    if src_id not in adj or dst_id not in adj:
        return []
    from collections import deque
    queue = deque([(src_id, [src_id])])
    seen = {src_id}
    while queue:
        cur, path = queue.popleft()
        for nxt in adj.get(cur, []):
            if nxt in seen:
                continue
            new_path = path + [nxt]
            if nxt == dst_id:
                return new_path
            seen.add(nxt)
            queue.append((nxt, new_path))
    return []


# ── Obsidian-style vault export (Phase 8) ────────────────────────────────────

def export_to_obsidian_zip(graph: dict, vector_store, out_path: Path) -> Path:
    """Write a ZIP containing one Markdown file per note, with [[wikilink]]
    references derived from the graph edges. Compatible with Obsidian vaults."""
    import zipfile

    # Map id → label for nice wikilink targets
    id_to_label = {n["id"]: n["label"] for n in graph["nodes"]}

    # Build adjacency for outgoing links
    adj: dict = {}
    for e in graph["edges"]:
        adj.setdefault(e["source"], []).append((e["target"], e["weight"], e["kind"]))
        adj.setdefault(e["target"], []).append((e["source"], e["weight"], e["kind"]))

    raw = vector_store.notes_col.get(include=["documents", "metadatas"])
    ids = raw.get("ids", [])
    docs = raw.get("documents", [])
    metas = raw.get("metadatas", [])

    used_filenames: set = set()

    def _unique_filename(base: str) -> str:
        """Avoid zipfile entry collisions when two notes share a sanitized name."""
        candidate = f"{base}.md"
        if candidate not in used_filenames:
            used_filenames.add(candidate)
            return candidate
        i = 2
        while f"{base} ({i}).md" in used_filenames:
            i += 1
        candidate = f"{base} ({i}).md"
        used_filenames.add(candidate)
        return candidate

    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for nid, doc, meta in zip(ids, docs, metas):
            meta = meta or {}
            label = id_to_label.get(nid, nid)
            # Safe filename
            safe = "".join(c for c in label if c.isalnum() or c in " _-")[:80].strip() or nid
            filename = _unique_filename(safe)

            front_matter = (
                "---\n"
                f"id: {nid}\n"
                f"category: {meta.get('category', 'reference')}\n"
                f"priority: {meta.get('priority', 'medium')}\n"
                f"source: {meta.get('source', '')}\n"
                "---\n\n"
            )
            body = doc or ""
            links_block = ""
            if nid in adj:
                links_block = "\n\n## Related\n"
                for tgt, weight, kind in sorted(adj[nid], key=lambda x: -x[1])[:6]:
                    target_label = id_to_label.get(tgt, tgt)
                    safe_target = "".join(
                        c for c in target_label if c.isalnum() or c in " _-"
                    )[:80].strip() or tgt
                    marker = " (duplicate)" if kind == "duplicate" else ""
                    links_block += f"- [[{safe_target}]] · {weight:.2f}{marker}\n"

            zf.writestr(filename, front_matter + body + links_block)

        # Add a small index file
        index_lines = ["# NoteMinds export\n\n"]
        for cat, members in graph["clusters"].items():
            index_lines.append(f"## {cat}\n")
            for nid in members:
                label = id_to_label.get(nid, nid)
                safe = "".join(c for c in label if c.isalnum() or c in " _-")[:80].strip() or nid
                index_lines.append(f"- [[{safe}]]\n")
            index_lines.append("\n")
        zf.writestr("_index.md", "".join(index_lines))

    return out_path
