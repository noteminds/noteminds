"""
Knowledge gap detector — proactive alerts about topics that need attention.

Checks:
  1. SRS cards overdue (not reviewed past next_review date)
  2. Topics where all cards have low ease_factor (struggling)
  3. Topics with no flashcards at all but notes exist (uncovered material)
  4. Quiz topics with low score history
"""
from datetime import date, timedelta
from collections import defaultdict


def detect_gaps(deck, vector_store=None, quiz_log: list = None) -> list:
    """
    Returns list of gap dicts, sorted by urgency desc.
    Each dict: {type, topic, message, urgency, action}
    """
    gaps = []
    gaps += _check_overdue_cards(deck)
    gaps += _check_struggling_topics(deck)
    gaps += _check_uncovered_notes(deck, vector_store)
    gaps += _check_quiz_performance(quiz_log or [])
    # Deduplicate by topic, keep highest urgency
    seen = {}
    for g in gaps:
        t = g["topic"]
        if t not in seen or g["urgency"] > seen[t]["urgency"]:
            seen[t] = g
    return sorted(seen.values(), key=lambda x: x["urgency"], reverse=True)


def _check_overdue_cards(deck) -> list:
    gaps = []
    topic_overdue = defaultdict(list)
    today = date.today()
    for card in deck.all_cards():
        if not card.next_review:
            continue
        nr = date.fromisoformat(card.next_review)
        days_overdue = (today - nr).days
        if days_overdue > 0:
            topic_overdue[card.topic or "general"].append(days_overdue)

    for topic, overdue_list in topic_overdue.items():
        max_overdue = max(overdue_list)
        count = len(overdue_list)
        urgency = min(1.0, 0.4 + max_overdue * 0.08 + count * 0.05)
        gaps.append({
            "type": "overdue",
            "topic": topic,
            "message": (
                f"**{topic}**: {count} card(s) overdue "
                f"(up to {max_overdue} day{'s' if max_overdue > 1 else ''} late)"
            ),
            "urgency": urgency,
            "action": f"Review flashcards on '{topic}'",
        })
    return gaps


def _check_struggling_topics(deck) -> list:
    gaps = []
    topic_ease = defaultdict(list)
    for card in deck.all_cards():
        topic_ease[card.topic or "general"].append(card.ease_factor)

    for topic, eases in topic_ease.items():
        avg_ease = sum(eases) / len(eases)
        if avg_ease < 2.0 and len(eases) >= 2:
            struggle_pct = sum(1 for e in eases if e < 1.8) / len(eases)
            urgency = min(0.85, (2.0 - avg_ease) / 0.7 * 0.6)
            gaps.append({
                "type": "struggling",
                "topic": topic,
                "message": (
                    f"**{topic}**: consistently difficult "
                    f"({struggle_pct:.0%} of cards rated Hard/Again)"
                ),
                "urgency": urgency,
                "action": f"Use Feynman technique on '{topic}' to find conceptual gaps",
            })
    return gaps


def _check_uncovered_notes(deck, vector_store) -> list:
    """Topics that appear in notes (education category) but have no flashcards."""
    if vector_store is None:
        return []
    try:
        result = vector_store.notes_col.get(
            where={"category": "education"},
            include=["metadatas", "documents"],
        )
        note_topics = set()
        metadatas = result.get("metadatas", []) or []
        documents = result.get("documents", []) or []
        for meta, doc in zip(metadatas, documents):
            # Prefer summary field; fall back to first words of document
            s = meta.get("summary", "") or (doc[:80] if doc else "")
            if s:
                topic = " ".join(s.split()[:4])
                note_topics.add(topic)
    except Exception:
        return []

    deck_topics = {(c.topic or "").lower() for c in deck.all_cards()}
    gaps = []
    for topic in note_topics:
        if topic.lower() in deck_topics:
            continue
        gaps.append({
            "type": "uncovered",
            "topic": topic,
            "message": f"**{topic}**: study notes exist but no flashcards created yet",
            "urgency": 0.35,
            "action": f"Generate flashcards from '{topic}' notes",
        })
    return gaps[:5]  # Limit to avoid noise


def _check_quiz_performance(quiz_log: list) -> list:
    """Topics where recent quiz average is below 60%."""
    if not quiz_log:
        return []
    topic_scores = defaultdict(list)
    cutoff = (date.today() - timedelta(days=14)).isoformat()
    for entry in quiz_log:
        if entry.get("date", "") >= cutoff:
            topic_scores[entry.get("topic", "general")].append(entry.get("pct", 100))

    gaps = []
    for topic, scores in topic_scores.items():
        avg = sum(scores) / len(scores)
        if avg < 60:
            urgency = min(0.75, (60 - avg) / 60 * 0.75)
            gaps.append({
                "type": "quiz_low",
                "topic": topic,
                "message": (
                    f"**{topic}**: quiz average {avg:.0f}% "
                    f"over last {len(scores)} session(s)"
                ),
                "urgency": urgency,
                "action": f"Re-study '{topic}' notes, then retake quiz",
            })
    return gaps


# ── Formatting ────────────────────────────────────────────────────────────────

TYPE_LABEL = {
    "overdue":    "Overdue review",
    "struggling": "Struggling topic",
    "uncovered":  "Notes without flashcards",
    "quiz_low":   "Quiz performance",
}


def format_gaps(gaps: list, max_show: int = 5) -> str:
    if not gaps:
        return "**No knowledge gaps detected.** You're on top of your material."

    lines = [f"## {len(gaps)} knowledge gap(s) detected\n"]
    for g in gaps[:max_show]:
        urgency = "High" if g["urgency"] > 0.7 else "Medium" if g["urgency"] > 0.4 else "Low"
        kind = TYPE_LABEL.get(g["type"], "Issue")
        lines.append(f"- [{urgency}] {kind} — {g['message']}")
        lines.append(f"  Suggested: {g['action']}\n")
    if len(gaps) > max_show:
        lines.append(f"…and {len(gaps) - max_show} more.")
    return "\n".join(lines)


def format_briefing_snippet(gaps: list) -> str:
    """Short version for morning briefing."""
    if not gaps:
        return "No knowledge gaps — you're on top of your reviews."
    top = gaps[0]
    return (
        f"Top knowledge gap: {top['topic']}. "
        f"Suggested action: {top['action']}."
    )
