"""
Learning analytics — quiz history, SRS retention, category breakdown.
All charts via matplotlib (no internet required).
"""
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import config

QUIZ_LOG_FILE = Path(config.QUIZ_LOG_FILE)


# ── Quiz result logging ───────────────────────────────────────────────────────

def log_quiz_result(topic: str, score: int, max_score: int, n_questions: int):
    """Append a quiz session result to the log."""
    entry = {
        "date": date.today().isoformat(),
        "topic": topic,
        "score": score,
        "max_score": max_score,
        "pct": round(score / max_score * 100) if max_score else 0,
        "n_questions": n_questions,
    }
    log = _load_log()
    log.append(entry)
    _save_log(log)


def load_quiz_log() -> list:
    """Return all quiz log entries. Public API — use this instead of _load_log."""
    if QUIZ_LOG_FILE.exists():
        try:
            return json.loads(QUIZ_LOG_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


# Internal alias kept for backward compatibility within this module
_load_log = load_quiz_log


def _save_log(log: list):
    QUIZ_LOG_FILE.write_text(
        json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# ── Chart generators ──────────────────────────────────────────────────────────

def chart_quiz_history(days: int = 30):
    """Line chart: quiz score % over the last N days."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    from datetime import datetime

    log = _load_log()
    if not log:
        return _empty_chart("No quiz history yet.\nTake a quiz to see your progress!")

    cutoff = date.today() - timedelta(days=days)
    recent = [e for e in log if date.fromisoformat(e["date"]) >= cutoff]

    if not recent:
        return _empty_chart(f"No quizzes in the last {days} days.")

    dates = [datetime.fromisoformat(e["date"]) for e in recent]
    scores = [e["pct"] for e in recent]

    fig, ax = plt.subplots(figsize=(8, 3.5))
    ax.plot(dates, scores, "o-", color="#6366f1", linewidth=2, markersize=6)
    ax.fill_between(dates, scores, alpha=0.15, color="#6366f1")
    ax.axhline(80, color="#22c55e", linestyle="--", alpha=0.5, label="80% target")
    ax.set_ylim(0, 105)
    ax.set_ylabel("Score %")
    ax.set_title("Quiz Performance Over Time")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    ax.legend(fontsize=9)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    return fig


def chart_srs_retention(deck):
    """Bar chart: retention rate (% correct reviews) per topic."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # Store (ease_factor, repetitions) per topic for accurate filtering
    topic_data = defaultdict(list)
    for card in deck.all_cards():
        t = card.topic or "general"
        topic_data[t].append((card.ease_factor, card.repetitions))

    if not topic_data:
        return _empty_chart("No flashcards yet.\nGenerate some in the Flashcards tab!")

    topics = list(topic_data.keys())[:12]
    # Retention proxy: ease_factor of reviewed (repetitions > 0) cards only.
    # New cards show 0% to make gaps obvious — not a misleading default 55%.
    retentions = []
    for t in topics:
        reviewed = [(ease, reps) for ease, reps in topic_data[t] if reps > 0]
        if not reviewed:
            retentions.append(0.0)
            continue
        avg_ease = sum(e for e, _ in reviewed) / len(reviewed)
        # Map ease 1.3–3.5 → 0–100%
        ret = max(0, min(100, (avg_ease - 1.3) / 2.2 * 100))
        retentions.append(ret)

    colors = ["#22c55e" if r >= 70 else "#f59e0b" if r >= 40 else "#ef4444"
              for r in retentions]

    fig, ax = plt.subplots(figsize=(8, max(3, len(topics) * 0.5)))
    bars = ax.barh(topics, retentions, color=colors)
    ax.set_xlim(0, 105)
    ax.set_xlabel("Retention estimate %")
    ax.set_title("Knowledge Retention by Topic")
    ax.axvline(70, color="#22c55e", linestyle="--", alpha=0.5)
    for bar, val in zip(bars, retentions):
        ax.text(bar.get_width() + 1, bar.get_y() + bar.get_height() / 2,
                f"{val:.0f}%", va="center", fontsize=9)
    fig.tight_layout()
    return fig


def chart_cards_due_forecast(deck, days: int = 14):
    """Bar chart: how many SRS cards are due each day for the next N days."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    today = date.today()
    counts = defaultdict(int)
    for card in deck.all_cards():
        if not card.next_review:
            counts[today.isoformat()] += 1
        else:
            nr = date.fromisoformat(card.next_review)
            if nr <= today + timedelta(days=days):
                counts[nr.isoformat()] += 1

    day_labels, day_counts = [], []
    for i in range(days):
        d = today + timedelta(days=i)
        day_labels.append(d.strftime("%b %d"))
        day_counts.append(counts.get(d.isoformat(), 0))

    fig, ax = plt.subplots(figsize=(8, 3))
    bars = ax.bar(day_labels, day_counts, color="#6366f1")
    bars[0].set_color("#ef4444")  # today in red
    ax.set_ylabel("Cards due")
    ax.set_title(f"Upcoming Reviews — Next {days} Days")
    plt.xticks(rotation=45, ha="right", fontsize=8)
    fig.tight_layout()
    return fig


def chart_category_breakdown(vector_store):
    """Pie chart: notes by category."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    stats = vector_store.get_stats()
    by_cat = stats.get("by_category", {})
    if not by_cat:
        return _empty_chart("No notes yet.")

    labels = list(by_cat.keys())
    sizes = [by_cat[l] for l in labels]

    COLORS = [
        "#6366f1","#22c55e","#f59e0b","#ef4444","#3b82f6",
        "#8b5cf6","#ec4899","#14b8a6","#f97316","#06b6d4",
        "#84cc16","#a78bfa","#fb923c","#34d399",
    ]

    fig, ax = plt.subplots(figsize=(7, 4))
    wedges, texts, autotexts = ax.pie(
        sizes, labels=labels, autopct="%1.0f%%",
        colors=COLORS[:len(labels)], startangle=140,
        pctdistance=0.82,
    )
    for t in autotexts:
        t.set_fontsize(8)
    ax.set_title("Notes by Category")
    fig.tight_layout()
    return fig


def text_summary(vector_store, deck) -> str:
    """Plain-text stats summary for the analytics page."""
    vs_stats = vector_store.get_stats()
    srs_stats = deck.stats()
    log = _load_log()

    avg_score = (sum(e["pct"] for e in log) / len(log)) if log else None

    lines = [
        f"📝 **{vs_stats['total_notes']} notes** across {len(vs_stats.get('by_category', {}))} categories",
        f"✅ **{vs_stats['total_tasks']} tasks** tracked",
        f"🃏 **{srs_stats['total']} flashcards** — {srs_stats['due_today']} due today",
        f"🧠 **{srs_stats['mature']} mature cards** (well-learned, interval >7 days)",
    ]
    if avg_score is not None:
        lines.append(f"📊 **Average quiz score:** {avg_score:.0f}% ({len(log)} sessions)")
    if srs_stats["due_today"] > 0:
        lines.append(f"\n⚠️ **{srs_stats['due_today']} cards due for review today!**")
    return "\n\n".join(lines)


def _empty_chart(msg: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 3))
    ax.text(0.5, 0.5, msg, ha="center", va="center", fontsize=12,
            color="#6b7280", transform=ax.transAxes)
    ax.axis("off")
    fig.tight_layout()
    return fig
