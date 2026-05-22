"""
Graph search & filtering.

Operates on the graph dict produced by `graph.build_graph` and returns the
subset of node ids that match a `GraphFilter`. Filtering is pure-Python so the
UI can also send the matched id set down to Cytoscape for highlighting without
re-running similarity math.

Filter semantics:
    - All non-empty filter fields are ANDed together.
    - Within a multi-value field (categories, priorities, …) values are ORed.
    - `query` matches against label, snippet and tags (case-insensitive substring).
    - `tags` matches if the node has *any* of the requested tags.
    - `date_from` / `date_to` are ISO strings; compared lexicographically
      against the stored ISO `created_at` (works because ISO-8601 sorts right).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional


@dataclass
class GraphFilter:
    query: str = ""
    categories: list[str] = field(default_factory=list)
    priorities: list[str] = field(default_factory=list)
    statuses: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)         # "note" / "concept"
    tags: list[str] = field(default_factory=list)
    date_from: Optional[str] = None                         # ISO date / datetime
    date_to: Optional[str] = None
    min_centrality: float = 0.0

    def is_empty(self) -> bool:
        return not (
            self.query.strip() or self.categories or self.priorities
            or self.statuses or self.types or self.tags
            or self.date_from or self.date_to or self.min_centrality > 0.0
        )


def _node_matches(node: dict, f: GraphFilter) -> bool:
    if f.categories and node.get("category") not in f.categories:
        return False
    if f.priorities and (node.get("priority") or "medium") not in f.priorities:
        return False
    if f.statuses and node.get("status", "active") not in f.statuses:
        return False
    if f.types and node.get("type", "note") not in f.types:
        return False
    if f.min_centrality > 0.0 and float(node.get("centrality") or 0.0) < f.min_centrality:
        return False

    node_tags = [str(t).lower() for t in (node.get("tags") or [])]
    if f.tags:
        wanted = {t.lower() for t in f.tags}
        if not wanted.intersection(node_tags):
            return False

    if f.date_from or f.date_to:
        created = node.get("created_at") or ""
        if f.date_from and (not created or created < f.date_from):
            return False
        if f.date_to and (not created or created > f.date_to):
            return False

    q = (f.query or "").strip().lower()
    if q:
        haystack_parts = [
            str(node.get("label") or ""),
            str(node.get("snippet") or ""),
            " ".join(str(t) for t in (node.get("tags") or [])),
        ]
        haystack = " ".join(haystack_parts).lower()
        if q not in haystack:
            return False

    return True


def apply_filter(graph: dict, f: GraphFilter) -> list[str]:
    """Return node ids matching the filter, preserving graph node order."""
    if not graph or not graph.get("nodes"):
        return []
    if f.is_empty():
        return [n["id"] for n in graph["nodes"]]
    return [n["id"] for n in graph["nodes"] if _node_matches(n, f)]


# ── Facet helpers (drive the UI dropdowns) ───────────────────────────────────

def collect_facets(graph: dict) -> dict:
    """Aggregate the distinct values present in the graph for each facet.

    The UI uses this so dropdowns only offer filters that would actually return
    something — and so tag/status options match what's really in the store
    rather than a hard-coded list.
    """
    cats: dict[str, int] = {}
    prios: dict[str, int] = {}
    statuses: dict[str, int] = {}
    types: dict[str, int] = {}
    tags: dict[str, int] = {}
    for n in graph.get("nodes", []):
        cats[n.get("category", "reference")] = cats.get(n.get("category", "reference"), 0) + 1
        p = n.get("priority") or "medium"
        prios[p] = prios.get(p, 0) + 1
        s = n.get("status", "active")
        statuses[s] = statuses.get(s, 0) + 1
        t = n.get("type", "note")
        types[t] = types.get(t, 0) + 1
        for tag in (n.get("tags") or []):
            tag = str(tag)
            tags[tag] = tags.get(tag, 0) + 1
    return {
        "categories": cats,
        "priorities": prios,
        "statuses": statuses,
        "types": types,
        "tags": tags,
    }


def filter_from_mapping(data: dict) -> GraphFilter:
    """Build a GraphFilter from a loose dict (e.g. UI state, JSON payload)."""
    def _as_list(v) -> list[str]:
        if v is None:
            return []
        if isinstance(v, str):
            return [v] if v else []
        return [str(x) for x in v if x is not None and x != ""]

    return GraphFilter(
        query=str(data.get("query") or "").strip(),
        categories=_as_list(data.get("categories")),
        priorities=_as_list(data.get("priorities")),
        statuses=_as_list(data.get("statuses")),
        types=_as_list(data.get("types")),
        tags=_as_list(data.get("tags")),
        date_from=(data.get("date_from") or None),
        date_to=(data.get("date_to") or None),
        min_centrality=float(data.get("min_centrality") or 0.0),
    )
