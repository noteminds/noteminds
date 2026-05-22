"""
Personalized study plan generator.
Looks at SRS weak spots + upcoming schedule → Gemma 4 builds a day-by-day plan.
"""
from datetime import date, timedelta

PLAN_PROMPT = """\
You are a personal study coach. Create a realistic, specific day-by-day study plan.

WEAK TOPICS from the student's flashcard reviews (sorted by urgency):
{weak_topics}

RECENT STUDY MATERIAL from the student's notes (categories and titles):
{recent_topics}

UPCOMING DEADLINES / EXAMS:
{schedule}

STUDY DAYS AVAILABLE: {days} days starting from today ({today})
DAILY STUDY TIME: {hours} hours/day

Rules:
- Anchor every day's actions to the WEAK TOPICS or RECENT STUDY MATERIAL above —
  do not invent unrelated subjects.
- Prioritize topics closest to deadlines.
- Interleave different subjects each day (don't block-study one topic all week).
- Include specific actions: "Review flashcards on X", "Take quiz on Y", "Re-read notes on Z".
- Be realistic about time — don't overfill days.
- Add a short rest/review day before each exam.

Respond in this format only:
DAY 1 ({date1}):
- [Xmin] action
- [Xmin] action

DAY 2 ({date2}):
...

WEEKLY FOCUS: <one sentence on the main theme of this week>
"""


def generate_plan(
    weak_topics: list,
    schedule_text: str,
    days: int = 7,
    hours_per_day: float = 2.0,
    model_generate=None,
    vector_store=None,
) -> str:
    """
    Generate a study plan as formatted text.
    weak_topics: list of (topic, urgency_score) tuples
    """
    # Pull a personalised slice of recent notes so the plan reflects what the
    # student is actually studying — without this, the model has no context
    # other than "general review" and produces a generic plan.
    recent_topics_text = "No notes available."
    if vector_store is not None:
        try:
            from collections import Counter
            raw = vector_store.notes_col.get(
                include=["metadatas"], limit=200,
            )
            metas = raw.get("metadatas", []) or []
            cat_counter: Counter = Counter()
            titles: list = []
            for m in metas:
                m = m or {}
                cat = m.get("category", "reference")
                cat_counter[cat] += 1
                t = m.get("source_title") or m.get("summary", "")
                if t:
                    titles.append(f"[{cat}] {t[:80]}")
            if titles:
                top_cats = ", ".join(
                    f"{c} ({n})" for c, n in cat_counter.most_common(5)
                )
                # Use up to 12 representative titles to keep prompt size small
                recent_topics_text = (
                    f"Categories: {top_cats}\n"
                    + "\n".join(f"- {t}" for t in titles[:12])
                )
        except Exception:
            pass

    if not weak_topics and not schedule_text and recent_topics_text == "No notes available.":
        return (
            "No weak topics, upcoming deadlines, or notes found.\n"
            "Add study notes and flashcards first, then try again."
        )

    today = date.today()
    # Ensure at least date1 and date2 are present (template always references both)
    date_labels = {
        f"date{i+1}": (today + timedelta(days=i)).strftime("%A, %B %d")
        for i in range(max(2, min(days, 14)))
    }

    topics_text = "\n".join(
        f"- {topic} (urgency: {score:.0%})"
        for topic, score in (weak_topics[:10] if weak_topics else [("General review", 0.5)])
    )

    prompt = PLAN_PROMPT.format(
        weak_topics=topics_text,
        recent_topics=recent_topics_text,
        schedule=schedule_text or "No upcoming events found.",
        days=days,
        hours=hours_per_day,
        today=today.strftime("%A, %B %d"),
        **{k: v for k, v in date_labels.items()},
    )

    if model_generate is None:
        return _fallback_plan(weak_topics, days, today)

    try:
        raw = model_generate([
            {
                "role": "system",
                "content": (
                    "You are a personal study coach. Respond ONLY in the day-by-day plan format "
                    "specified — DAY N (date): followed by bullet actions. No preamble, no commentary."
                ),
            },
            {"role": "user", "content": prompt},
        ])
        return raw.strip()
    except Exception as e:
        print(f"Study plan generation error: {e}")
        return _fallback_plan(weak_topics, days, today)


def _fallback_plan(weak_topics: list, days: int, today: date) -> str:
    """Simple round-robin plan without model."""
    topics = [t for t, _ in weak_topics] if weak_topics else ["General review"]
    lines = ["## Study Plan\n"]
    for i in range(days):
        day = today + timedelta(days=i)
        topic = topics[i % len(topics)]
        lines.append(f"**{day.strftime('%A, %B %d')}**")
        lines.append(f"- [30 min] Flashcard review: {topic}")
        lines.append(f"- [20 min] Quiz: {topic}")
        lines.append(f"- [10 min] Re-read notes on {topic}\n")
    return "\n".join(lines)


def get_weak_topics(deck) -> list:
    """
    Extract weak topics from SRS deck.
    Returns list of (topic, urgency_score) sorted by urgency desc.
    """
    topic_stats: dict = {}
    for card in deck.all_cards():
        t = card.topic or "general"
        if t not in topic_stats:
            topic_stats[t] = {"ease_sum": 0, "count": 0, "due": 0}
        topic_stats[t]["ease_sum"] += card.ease_factor
        topic_stats[t]["count"] += 1
        if card.is_due:
            topic_stats[t]["due"] += 1

    result = []
    for topic, s in topic_stats.items():
        avg_ease = s["ease_sum"] / s["count"] if s["count"] else 2.5
        # Lower ease = harder topic → higher urgency
        # ease range: 1.3 (hardest) to ~3.5 (easiest)
        urgency = max(0.0, min(1.0, (3.0 - avg_ease) / 1.7))
        # Boost for due cards
        if s["due"] > 0:
            urgency = min(1.0, urgency + 0.2)
        result.append((topic, urgency))

    return sorted(result, key=lambda x: x[1], reverse=True)
