"""
Strict data schemas for NoteMinds (Pydantic v2).

One source of truth for every persisted entity. Bridges in-memory typed models
with the flat key/value world of ChromaDB metadata (which only accepts
str/int/float/bool/None — lists are JSON-encoded as strings).

Bump SCHEMA_VERSION whenever the on-disk shape changes; add a migration in
`migrations.py` for each bump.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

import config

SCHEMA_VERSION = 2  # ChromaDB notes metadata
EDGES_SCHEMA_VERSION = 1  # edges.json
GOALS_SCHEMA_VERSION = 1  # goals.json

GoalStatus = Literal["active", "completed", "archived"]

NoteCategory = Literal[
    "todo", "urgent", "shopping", "watchlist", "education", "meeting",
    "contact", "idea", "health", "finance", "travel", "reminder",
    "event", "reference",
]
Priority = Literal["high", "medium", "low"]
NoteStatus = Literal["active", "archived", "deleted"]
FieldSource = Literal["llm", "user"]
ImportSource = str  # free-form: "manual", "ui", "voice", "vision", "wifi", "sample", "batch", importer ids
EdgeKind = Literal["related", "contradicts", "follows", "duplicate_of"]
SYMMETRIC_EDGE_KINDS: frozenset[str] = frozenset({"related", "contradicts"})


class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        str_strip_whitespace=False,
    )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _parse_iso(value: str | datetime | None) -> Optional[datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def make_title(structured: str, raw: str, fallback: str) -> str:
    """Derive a canonical title once at creation. Never recomputed afterwards
    (user edits in archive UI are the only way to change it)."""
    for src in (structured, raw):
        if not src:
            continue
        first = src.strip().splitlines()[0] if src.strip() else ""
        first = first.lstrip("#").strip()
        if first:
            return first[:80]
    return (fallback or "Untitled")[:80]


# ── Note ──────────────────────────────────────────────────────────────────────

class Note(StrictModel):
    """Canonical note. `structured` is the displayed/embedded text;
    `raw` is the immutable original."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    schema_version: int = SCHEMA_VERSION

    title: str
    raw: str
    structured: str

    category: NoteCategory = "reference"
    category_source: FieldSource = "llm"
    category_suggested: Optional[NoteCategory] = None

    priority: Optional[Priority] = "medium"
    summary: str = ""

    tags: list[str] = Field(default_factory=list)
    tasks: list[str] = Field(default_factory=list)
    people: list[str] = Field(default_factory=list)
    dates: list[str] = Field(default_factory=list)

    source: ImportSource = "manual"
    source_file: str = ""

    status: NoteStatus = "active"
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
    deleted_at: Optional[datetime] = None

    @field_validator("tags", "tasks", "people", "dates", mode="before")
    @classmethod
    def _coerce_list(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            # tolerate JSON-encoded strings from metadata round-trip
            v = v.strip()
            if not v:
                return []
            if v.startswith("["):
                try:
                    parsed = json.loads(v)
                    if isinstance(parsed, list):
                        return [str(x).strip() for x in parsed if str(x).strip()]
                except Exception:
                    pass
            return [s.strip() for s in v.split(",") if s.strip()]
        return [str(x).strip() for x in v if str(x).strip()]

    @field_validator("tags", mode="after")
    @classmethod
    def _lower_tags(cls, v: list[str]) -> list[str]:
        return [t.lower() for t in v]

    # ── ChromaDB bridge ──────────────────────────────────────────────────────

    def document_text(self) -> str:
        """The text stored in Chroma `documents` and embedded for search."""
        return self.structured or self.raw

    def to_chroma_metadata(self) -> dict:
        """Flat dict suitable for ChromaDB metadata. Lists are JSON-encoded.
        Datetimes are ISO-8601 UTC strings."""
        return {
            "schema_version": self.schema_version,
            "title": self.title,
            "raw": self.raw,
            "category": self.category,
            "category_source": self.category_source,
            "category_suggested": self.category_suggested or "",
            "priority": self.priority or "",
            "summary": self.summary[:500],
            "tags": json.dumps(self.tags, ensure_ascii=False),
            "tasks": json.dumps(self.tasks, ensure_ascii=False),
            "people": json.dumps(self.people, ensure_ascii=False),
            "dates": json.dumps(self.dates, ensure_ascii=False),
            "source": self.source,
            "source_file": self.source_file,
            # back-compat alias for legacy graph.py readers
            "source_title": self.title,
            "status": self.status,
            "created_at": _iso(self.created_at),
            "updated_at": _iso(self.updated_at),
            "deleted_at": _iso(self.deleted_at) if self.deleted_at else "",
        }

    @classmethod
    def from_chroma(cls, note_id: str, document: str, metadata: dict) -> "Note":
        """Rebuild a Note from ChromaDB row. Tolerates missing v1 fields."""
        meta = metadata or {}
        structured = document or meta.get("structured", "") or ""
        raw = meta.get("raw") or structured
        title = meta.get("title") or meta.get("source_title") \
            or make_title(structured, raw, note_id)

        category = meta.get("category", "reference")
        if category not in config.NOTE_CATEGORIES:
            category = "reference"

        priority = meta.get("priority") or "medium"
        if priority not in config.PRIORITY_LEVELS:
            priority = None if priority in ("", None) else "medium"

        created = _parse_iso(meta.get("created_at")) or _utcnow()
        updated = _parse_iso(meta.get("updated_at")) or created

        return cls(
            id=note_id,
            schema_version=int(meta.get("schema_version", 1)),
            title=title,
            raw=raw,
            structured=structured,
            category=category,
            category_source=meta.get("category_source", "llm"),
            category_suggested=(meta.get("category_suggested") or None),
            priority=priority,
            summary=meta.get("summary", ""),
            tags=meta.get("tags", []),
            tasks=meta.get("tasks", []),
            people=meta.get("people", []),
            dates=meta.get("dates", []),
            source=meta.get("source", "manual"),
            source_file=meta.get("source_file", ""),
            status=meta.get("status", "active"),
            created_at=created,
            updated_at=updated,
            deleted_at=_parse_iso(meta.get("deleted_at")),
        )


# ── Edges ─────────────────────────────────────────────────────────────────────

class Edge(StrictModel):
    a: str
    b: str
    kind: EdgeKind = "related"
    note: Optional[str] = None
    created_at: datetime = Field(default_factory=_utcnow)


class SuppressedEdge(StrictModel):
    a: str
    b: str


class EdgesFile(StrictModel):
    schema_version: int = EDGES_SCHEMA_VERSION
    manual: list[Edge] = Field(default_factory=list)
    suppressed: list[SuppressedEdge] = Field(default_factory=list)


def edge_key(a: str, b: str, kind: str) -> tuple[str, str, str]:
    """Canonical key for dedup. Symmetric kinds get sorted endpoints;
    directional kinds preserve order."""
    if kind in SYMMETRIC_EDGE_KINDS:
        a, b = sorted((a, b))
    return (a, b, kind)


# ── Goals ─────────────────────────────────────────────────────────────────────

class Goal(StrictModel):
    id: str = Field(default_factory=lambda: f"goal::{uuid.uuid4().hex[:12]}")
    title: str
    description: str = ""
    linked_note_ids: list[str] = Field(default_factory=list)
    status: GoalStatus = "active"
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class GoalsFile(StrictModel):
    schema_version: int = GOALS_SCHEMA_VERSION
    goals: list[Goal] = Field(default_factory=list)
