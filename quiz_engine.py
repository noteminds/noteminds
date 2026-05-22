"""
Quiz engine — generates questions from notes and evaluates student answers.
All inference via Gemma 4 (same model_generate callable as the rest of the app).
"""
import re
from dataclasses import dataclass, field
from typing import Optional

GENERATE_PROMPT = """\
You are a teacher creating a quiz from student notes.

TOPIC: {topic}
NOTES:
{text}

Generate exactly {n} quiz questions strictly about the topic "{topic}".
Every question MUST be derivable from the NOTES above. Do not invent questions
about unrelated subjects. If the notes do not cover the topic, write questions
that test the closest material available rather than fabricating new content.

Mix types: factual recall, concept explanation, and application.
Difficulty: {difficulty}

Use EXACTLY this format for each question (blank line between questions):
QUESTION: <question text>
ANSWER: <concise correct answer>
DIFFICULTY: <easy|medium|hard>
HINT: <one-sentence hint without giving away the answer>"""

EVALUATE_PROMPT = """\
You are a strict but fair teacher evaluating a student's answer.

Question: {question}
Correct answer: {correct_answer}
Student's answer: {student_answer}

Evaluate whether the student understood the concept. Minor wording differences are fine.
Respond using EXACTLY this format:
SCORE: <integer 0-10>
CORRECT: <yes|partial|no>
FEEDBACK: <1-2 sentences: what was right, what was wrong or missing>
EXPLANATION: <brief explanation of the correct answer for learning>"""


@dataclass
class QuizQuestion:
    question: str
    answer: str
    difficulty: str = "medium"
    hint: str = ""


@dataclass
class QuizResult:
    question: QuizQuestion
    student_answer: str
    score: int = 0
    correct: str = "no"      # "yes" | "partial" | "no"
    feedback: str = ""
    explanation: str = ""


@dataclass
class QuizSession:
    questions: list = field(default_factory=list)
    results: list = field(default_factory=list)
    current_index: int = 0
    topic: str = ""

    @property
    def is_done(self) -> bool:
        return self.current_index >= len(self.questions)

    @property
    def current_question(self) -> Optional[QuizQuestion]:
        if self.is_done:
            return None
        return self.questions[self.current_index]

    @property
    def score_summary(self) -> dict:
        if not self.results:
            return {"total": 0, "max": 0, "pct": 0, "correct": 0, "partial": 0, "wrong": 0}
        total = sum(r.score for r in self.results)
        max_score = len(self.results) * 10
        counts = {"yes": 0, "partial": 0, "no": 0}
        for r in self.results:
            counts[r.correct] = counts.get(r.correct, 0) + 1
        return {
            "total": total,
            "max": max_score,
            "pct": round(total / max_score * 100) if max_score else 0,
            "correct": counts["yes"],
            "partial": counts["partial"],
            "wrong": counts["no"],
        }


def generate_questions(
    text: str,
    n: int = 5,
    difficulty: str = "medium",
    model_generate=None,
    topic: str = "",
) -> list:
    """
    Generate QuizQuestion objects from note text.
    Falls back to simple keyword extraction if model unavailable.
    """
    if model_generate is None:
        return _fallback_questions(text, n)

    prompt = GENERATE_PROMPT.format(
        text=text[:8000], n=n, difficulty=difficulty,
        topic=topic or "the material",
    )
    try:
        raw = model_generate([
            {"role": "system", "content": "You are a quiz generator. Respond using EXACTLY the format specified — one question block per blank line."},
            {"role": "user", "content": prompt},
        ])
        return _parse_questions(raw)
    except Exception as e:
        print(f"Quiz generation error: {e}")
        return _fallback_questions(text, n)


def evaluate_answer(
    question: QuizQuestion,
    student_answer: str,
    model_generate=None,
) -> QuizResult:
    """
    Evaluate student_answer against the correct answer using Gemma 4.
    Falls back to simple keyword matching if model unavailable.
    """
    if not student_answer.strip():
        return QuizResult(
            question=question,
            student_answer=student_answer,
            score=0,
            correct="no",
            feedback="No answer provided.",
            explanation=question.answer,
        )

    if model_generate is None:
        return _fallback_evaluate(question, student_answer)

    prompt = EVALUATE_PROMPT.format(
        question=question.question,
        correct_answer=question.answer,
        student_answer=student_answer,
    )
    try:
        raw = model_generate([
            {"role": "system", "content": "You are a strict but fair teacher. Respond using EXACTLY the format specified — SCORE, CORRECT, FEEDBACK, EXPLANATION on separate lines."},
            {"role": "user", "content": prompt},
        ])
        return _parse_evaluation(question, student_answer, raw)
    except Exception as e:
        print(f"Quiz evaluation error: {e}")
        return _fallback_evaluate(question, student_answer)


def create_session(
    notes_text: str,
    topic: str = "",
    n: int = 5,
    difficulty: str = "medium",
    model_generate=None,
) -> QuizSession:
    questions = generate_questions(notes_text, n=n, difficulty=difficulty,
                                   model_generate=model_generate, topic=topic)
    return QuizSession(questions=questions, topic=topic)


# ── Parsers ───────────────────────────────────────────────────────────────────

def _parse_questions(raw: str) -> list:
    """
    Parse questions from model output.
    Splits on QUESTION: markers (robust vs. blank-line splitting, which
    fails when Gemma uses single newlines between questions).
    """
    # Lookahead split: each block starts with QUESTION:
    blocks = re.split(r"(?=QUESTION:)", raw.strip(), flags=re.IGNORECASE)
    # Fallback: if no QUESTION: markers found, try blank-line split
    if len(blocks) <= 1:
        blocks = re.split(r"\n{2,}", raw.strip())

    questions = []
    for block in blocks:
        if not block.strip():
            continue

        def _f(name, blk=block):
            m = re.search(rf"^{name}:\s*(.+)$", blk, re.MULTILINE | re.IGNORECASE)
            return m.group(1).strip() if m else ""

        q = _f("QUESTION")
        a = _f("ANSWER")
        if q and a:
            questions.append(QuizQuestion(
                question=q,
                answer=a,
                difficulty=_f("DIFFICULTY") or "medium",
                hint=_f("HINT"),
            ))
    return questions


def _parse_evaluation(question: QuizQuestion, student_answer: str, raw: str) -> QuizResult:
    def _f(name, default=""):
        m = re.search(rf"^{name}:\s*(.+)$", raw, re.MULTILINE | re.IGNORECASE)
        return m.group(1).strip() if m else default

    score_str = _f("SCORE", "0")
    try:
        score = max(0, min(10, int(re.search(r"\d+", score_str).group())))
    except Exception:
        score = 0

    correct = _f("CORRECT", "no").lower()
    if correct not in ("yes", "partial", "no"):
        correct = "yes" if score >= 7 else ("partial" if score >= 4 else "no")

    return QuizResult(
        question=question,
        student_answer=student_answer,
        score=score,
        correct=correct,
        feedback=_f("FEEDBACK", "Answer evaluated."),
        explanation=_f("EXPLANATION", question.answer),
    )


# ── Fallbacks (no model) ──────────────────────────────────────────────────────

def _fallback_questions(text: str, n: int) -> list:
    """Extract sentences and turn them into fill-in-the-blank questions."""
    sentences = [s.strip() for s in re.split(r"[.!?]", text) if len(s.strip()) > 30]
    questions = []
    for s in sentences[:n]:
        words = s.split()
        if len(words) < 5:
            continue
        # Blank out a key word (longest word not at start)
        key = max(words[2:], key=len, default=words[-1])
        blank = s.replace(key, "______", 1)
        questions.append(QuizQuestion(
            question=f"Fill in the blank: {blank}",
            answer=key,
            difficulty="easy",
            hint=f"The word has {len(key)} letters.",
        ))
    return questions


def _fallback_evaluate(question: QuizQuestion, student_answer: str) -> QuizResult:
    """Keyword overlap scoring when model is unavailable."""
    correct_words = set(question.answer.lower().split())
    student_words = set(student_answer.lower().split())
    overlap = len(correct_words & student_words)
    ratio = overlap / len(correct_words) if correct_words else 0
    score = round(ratio * 10)
    correct = "yes" if score >= 7 else ("partial" if score >= 4 else "no")
    return QuizResult(
        question=question,
        student_answer=student_answer,
        score=score,
        correct=correct,
        feedback=f"Keyword match: {overlap}/{len(correct_words)} key terms found.",
        explanation=question.answer,
    )


# ── Formatting helpers for UI ─────────────────────────────────────────────────

def format_result(result: QuizResult) -> str:
    # Plain prose — no emoji decoration, per project output-style rules.
    verdict = {"yes": "Correct", "partial": "Partially correct",
               "no": "Incorrect"}.get(result.correct, "Evaluated")
    lines = [
        f"**{verdict} — {result.score}/10.** {result.feedback}",
        f"*Reference:* {result.explanation}",
    ]
    return "\n\n".join(lines)


EXPLAIN_PROMPT = """\
A student answered a quiz question incorrectly. Give a thorough, encouraging explanation.

Question: {question}
Correct answer: {correct_answer}
Student's answer: {student_answer}

Related notes from their knowledge base:
{context}

Explain:
1. Why the correct answer is right (with reasoning)
2. What misconception likely caused the error
3. A memory trick or analogy to remember this
4. One follow-up question to solidify understanding

Be encouraging and specific. Use simple language."""


def explain_wrong_answer(
    result: QuizResult,
    context_notes: str = "",
    model_generate=None,
) -> str:
    """Generate a detailed explanation for a wrong/partial answer."""
    if model_generate is None:
        return (
            f"**Correct answer:** {result.question.answer}\n\n"
            f"*Connect to the internet or load the model for a detailed explanation.*"
        )
    prompt = EXPLAIN_PROMPT.format(
        question=result.question.question,
        correct_answer=result.question.answer,
        student_answer=result.student_answer,
        context=context_notes[:1500] if context_notes else "No additional context available.",
    )
    try:
        return model_generate([{"role": "user", "content": prompt}])
    except Exception as e:
        return f"Explanation unavailable: {e}\n\n**Correct answer:** {result.question.answer}"


def format_summary(session: QuizSession) -> str:
    s = session.score_summary
    grade = "A" if s["pct"] >= 90 else "B" if s["pct"] >= 75 else "C" if s["pct"] >= 60 else "D"
    lines = [
        f"## Quiz complete — Grade {grade} ({s['pct']}%)",
        f"**Score:** {s['total']}/{s['max']} points",
        f"Correct: {s['correct']} · Partial: {s['partial']} · Wrong: {s['wrong']}",
    ]
    if s["pct"] < 60:
        lines.append("\nSuggestion: review this topic and try again.")
    elif s["pct"] < 80:
        lines.append("\nGood effort. A few more passes and you'll nail it.")
    else:
        lines.append("\nExcellent — you know this material well.")
    return "\n".join(lines)
