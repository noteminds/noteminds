"""
Spaced Repetition System using the SM-2 algorithm (same as Anki).

SM-2 reference: Wozniak, P.A. (1990). Optimization of learning.
  https://www.supermemo.com/en/archives1990-2015/english/ol/sm2

Card lifecycle:
  New → first review → scheduled at +1d → +6d → grows by ease_factor each time.
  A "hard" rating resets the card to day 1.
  Ease factor starts at 2.5, min 1.3 — cards that are always hard get reviewed more often.
"""
import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import date, timedelta
from pathlib import Path

import config

CARDS_FILE = Path(config.SRS_CARDS_FILE)


@dataclass
class Card:
    id: str
    front: str            # question / concept
    back: str             # answer / definition
    note_id: str = ""     # source note id
    topic: str = ""

    # SM-2 state
    ease_factor: float = 2.5
    interval: int = 0         # days until next review
    repetitions: int = 0      # consecutive correct reviews
    next_review: str = ""     # ISO date string, "" = due now

    created_at: str = field(default_factory=lambda: date.today().isoformat())
    last_reviewed: str = ""

    @property
    def is_due(self) -> bool:
        if not self.next_review:
            return True
        return date.fromisoformat(self.next_review) <= date.today()

    @property
    def days_until_due(self) -> int:
        if not self.next_review:
            return 0
        delta = date.fromisoformat(self.next_review) - date.today()
        return max(0, delta.days)


# ── SM-2 core ─────────────────────────────────────────────────────────────────

def sm2_update(card: Card, quality: int) -> Card:
    """
    Update card scheduling after a review.

    quality: 0-5
      0 — complete blackout
      1 — wrong, remembered on hint
      2 — wrong, but answer seemed easy in retrospect
      3 — correct, significant difficulty
      4 — correct, some hesitation
      5 — perfect recall

    Returns updated card (mutated in place and returned).
    """
    quality = max(0, min(5, quality))

    if quality < 3:
        # Reset — review tomorrow and next day
        card.repetitions = 0
        card.interval = 1
    else:
        if card.repetitions == 0:
            card.interval = 1
        elif card.repetitions == 1:
            card.interval = 6
        else:
            card.interval = round(card.interval * card.ease_factor)
        card.repetitions += 1

    # Update ease factor
    card.ease_factor = max(
        1.3,
        card.ease_factor + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02),
    )

    card.last_reviewed = date.today().isoformat()
    card.next_review = (date.today() + timedelta(days=card.interval)).isoformat()
    return card


# Quality label ↔ int mapping shown to the user
QUALITY_LABELS = {
    "Again (forgot)": 0,
    "Hard":           2,
    "Good":           4,
    "Easy":           5,
}


# ── Card deck (persistence) ───────────────────────────────────────────────────

class CardDeck:
    def __init__(self, path: Path = CARDS_FILE):
        self.path = path
        self._cards: dict[str, Card] = {}
        self._load()

    def _load(self):
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self._cards = {d["id"]: Card(**d) for d in raw}
            except Exception as e:
                print(f"WARNING: Could not load SRS cards ({e}). Starting with empty deck.")
                self._cards = {}

    def _save(self):
        data = [asdict(c) for c in self._cards.values()]
        self.path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def add(self, front: str, back: str, topic: str = "", note_id: str = "") -> Card:
        card = Card(
            id=str(uuid.uuid4())[:8],
            front=front,
            back=back,
            topic=topic,
            note_id=note_id,
        )
        self._cards[card.id] = card
        self._save()
        return card

    def review(self, card_id: str, quality: int) -> Card:
        card = self._cards[card_id]
        sm2_update(card, quality)
        self._save()
        return card

    def due_today(self) -> list:
        return [c for c in self._cards.values() if c.is_due]

    def all_cards(self) -> list:
        return list(self._cards.values())

    def by_topic(self, topic: str) -> list:
        t = topic.lower()
        return [c for c in self._cards.values() if t in c.topic.lower()]

    def stats(self) -> dict:
        cards = list(self._cards.values())
        due = [c for c in cards if c.is_due]
        young = [c for c in cards if not c.is_due and c.interval <= 7]
        mature = [c for c in cards if not c.is_due and c.interval > 7]
        return {
            "total": len(cards),
            "due_today": len(due),
            "young": len(young),     # interval ≤7 days
            "mature": len(mature),   # interval >7 days — well-learned
            "new": sum(1 for c in cards if c.repetitions == 0),
        }

    def delete(self, card_id: str):
        self._cards.pop(card_id, None)
        self._save()

    def export_anki_csv(self, path: str = None) -> str:
        """
        Export cards as Anki-importable TSV.
        Format: front[TAB]back[TAB]tags
        Import in Anki: File → Import → select file, separator=Tab.
        Returns file path.
        """
        import csv
        if path is None:
            path = str(CARDS_FILE.parent / "anki_export.txt")
        with open(path, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, delimiter="\t")
            for c in self._cards.values():
                tags = c.topic.replace(" ", "_") if c.topic else "noteminds"
                writer.writerow([c.front, c.back, tags])
        return path


# ── Auto-generate cards from notes ───────────────────────────────────────────

FLASHCARD_PROMPT = """\
You are creating flashcards from study notes for spaced repetition.

NOTES:
{text}

Generate {n} flashcards. Each card should test ONE specific concept, fact, or definition.
Prefer atomic cards (one idea per card) over broad questions.

Use EXACTLY this format (blank line between cards):
FRONT: <question or prompt>
BACK: <concise answer, 1-3 sentences max>
TOPIC: <sub-topic label>"""


def generate_cards_from_notes(
    text: str,
    topic: str = "",
    n: int = 10,
    model_generate=None,
) -> list:
    """
    Generate Card objects from note text using Gemma 4.
    Returns list of Card (not yet saved to deck).
    """
    if model_generate is None:
        return _fallback_cards(text, topic, n)

    prompt = FLASHCARD_PROMPT.format(text=text[:8000], n=n)
    try:
        raw = model_generate([
            {"role": "system", "content": "You are a flashcard generator for spaced repetition. Respond using EXACTLY the format specified — FRONT, BACK, TOPIC on separate lines, one blank line between cards."},
            {"role": "user", "content": prompt},
        ])
        return _parse_cards(raw, topic)
    except Exception as e:
        print(f"Flashcard generation error: {e}")
        return _fallback_cards(text, topic, n)


def _parse_cards(raw: str, topic: str) -> list:
    """
    Parse flashcards from model output.
    Splits on FRONT: markers (robust vs. blank-line splitting).
    """
    import re
    # Lookahead split: each block starts with FRONT:
    blocks = re.split(r"(?=FRONT:)", raw.strip(), flags=re.IGNORECASE)
    # Fallback: blank-line split if no FRONT: markers found
    if len(blocks) <= 1:
        blocks = re.split(r"\n{2,}", raw.strip())

    cards = []
    for block in blocks:
        if not block.strip():
            continue

        def _f(name, blk=block):
            m = re.search(rf"^{name}:\s*(.+)$", blk, re.MULTILINE | re.IGNORECASE)
            return m.group(1).strip() if m else ""

        front = _f("FRONT")
        back = _f("BACK")
        if front and back:
            cards.append(Card(
                id=str(uuid.uuid4())[:8],
                front=front,
                back=back,
                topic=_f("TOPIC") or topic,
            ))
    return cards


def _fallback_cards(text: str, topic: str, n: int) -> list:
    """Split text into sentence pairs as simple Q&A."""
    import re
    sentences = [s.strip() for s in re.split(r"[.!?\n]", text) if len(s.strip()) > 20]
    cards = []
    for s in sentences[:n]:
        words = s.split()
        if len(words) < 4:
            continue
        key = max(words[1:], key=len)
        blank = s.replace(key, "______", 1)
        cards.append(Card(
            id=str(uuid.uuid4())[:8],
            front=f"Complete: {blank}",
            back=key,
            topic=topic,
        ))
    return cards


# ── Feynman Technique ─────────────────────────────────────────────────────────

FEYNMAN_EVAL_PROMPT = """\
A student is explaining a concept using the Feynman Technique (explain it simply, as if to a child).

CONCEPT: {concept}
REFERENCE NOTES: {notes}
STUDENT EXPLANATION: {explanation}

Evaluate the explanation:
1. Does it cover the core idea correctly?
2. Is it simple enough for a non-expert?
3. What key points are missing or wrong?
4. What specific gaps in understanding does this reveal?

Respond using EXACTLY this format:
SCORE: <integer 0-10>
GAPS: <comma-separated list of missing/wrong concepts, or "none">
FEEDBACK: <2-3 sentences of constructive feedback>
SIMPLIFIED: <a model simple explanation of the concept in 2-4 sentences>"""


def evaluate_feynman(
    concept: str,
    student_explanation: str,
    reference_notes: str = "",
    model_generate=None,
) -> dict:
    """
    Evaluate a Feynman-technique explanation.
    Returns dict with score, gaps, feedback, simplified.
    """
    if not student_explanation.strip():
        return {
            "score": 0,
            "gaps": ["No explanation provided"],
            "feedback": "Please write your explanation first.",
            "simplified": "",
        }

    if model_generate is None:
        return {
            "score": 5,
            "gaps": ["Model not available — manual review needed"],
            "feedback": "Could not auto-evaluate. Ask a peer to review your explanation.",
            "simplified": "",
        }

    prompt = FEYNMAN_EVAL_PROMPT.format(
        concept=concept,
        notes=reference_notes[:2000] if reference_notes else "(no reference notes provided)",
        explanation=student_explanation[:1500],
    )
    try:
        import re
        raw = model_generate([{"role": "user", "content": prompt}])

        def _f(name, default=""):
            """Single-line fields: SCORE, GAPS."""
            m = re.search(rf"^{name}:\s*(.+)$", raw, re.MULTILINE | re.IGNORECASE)
            return m.group(1).strip() if m else default

        def _f_multi(name, default=""):
            """Multi-line field: captures until next field marker or end of string."""
            m = re.search(
                rf"^{name}:\s*(.+?)(?=\n[A-Z]{{2,}}:|$\Z)",
                raw, re.MULTILINE | re.IGNORECASE | re.DOTALL
            )
            return m.group(1).strip() if m else default

        def _f_last(name, default=""):
            """Last field in template — greedy grab to end of string."""
            m = re.search(rf"^{name}:\s*(.+)", raw, re.MULTILINE | re.IGNORECASE | re.DOTALL)
            return m.group(1).strip() if m else default

        score_str = _f("SCORE", "5")
        try:
            score = max(0, min(10, int(re.search(r"\d+", score_str).group())))
        except Exception:
            score = 5

        gaps_raw = _f("GAPS", "none")
        gaps = [] if gaps_raw.lower() == "none" else [g.strip() for g in gaps_raw.split(",")]

        return {
            "score": score,
            "gaps": gaps,
            "feedback": _f_multi("FEEDBACK", "Keep practising!"),
            "simplified": _f_last("SIMPLIFIED", ""),   # last field — grab all
        }
    except Exception as e:
        print(f"Feynman evaluation error: {e}")
        return {
            "score": 0,
            "gaps": [str(e)],
            "feedback": "Evaluation failed — try again.",
            "simplified": "",
        }


# ── Formatting ────────────────────────────────────────────────────────────────

def format_due_summary(deck) -> str:
    if deck is None:
        return "Flashcard deck loading…"
    s = deck.stats()
    if s["total"] == 0:
        return "No flashcards yet. Generate some from your study notes!"
    lines = [
        f"**{s['due_today']} card(s) due today** out of {s['total']} total",
        f"🟢 Mature (>7d interval): {s['mature']}  "
        f"🟡 Young: {s['young']}  "
        f"🆕 New: {s['new']}",
    ]
    return "\n".join(lines)


def format_feynman_result(result: dict) -> str:
    score = result["score"]
    icon = "🟢" if score >= 8 else "🟡" if score >= 5 else "🔴"
    lines = [f"{icon} **Feynman score: {score}/10**", "", result["feedback"]]
    if result["gaps"]:
        lines += ["", "**Gaps identified:**"]
        lines += [f"- {g}" for g in result["gaps"]]
    if result["simplified"]:
        lines += ["", "**Model explanation:**", f"*{result['simplified']}*"]
    return "\n".join(lines)
