"""Deterministic learning evidence and mastery engine.

Policy (evidence-policy-v1.0):
- 0 distinct assessed questions: unassessed
- 1-2 distinct assessed questions: limited
- >=3 distinct assessed questions (latest eligible result per distinct question, up to 10):
  - <60% correct: needs_practice
  - 60-79% correct: developing
  - >=80% correct: consistent_recent_practice

Only server-graded quiz evidence updates verified mastery.
Repeated submissions do not inflate mastery/XP because QuizAttempt is unique per (quiz,user)
and evidence rows are deduped by (user, attempt, question_index, concept).
"""
from __future__ import annotations

import hashlib
from django.db import transaction
from django.utils import timezone

from .models import ConceptMastery, CourseConcept, LearningEvidence, MasterySnapshot, QuestionConcept

ALGO = "evidence-policy-v1.0"
MAX_DISTINCT = 10


def _question_key(quiz_id, question_index: int) -> str:
    return f"{quiz_id}:{question_index}"


def _hash_question(question: dict) -> str:
    text = (question.get("question") or "") + "\n" + "\n".join(question.get("options") or [])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:64]


_STOP_TOKENS = {
    "les", "des", "une", "est", "pour", "avec", "dans", "sur", "aux", "être", "le", "la", "de", "du",
    "the", "and", "for", "with", "are", "this", "that", "from", "what", "which", "can", "when",
}


def _tokens(text):
    import re as _re

    out = set()
    for tok in _re.findall(r"\w{3,}", (text or "").casefold()):
        if tok in _STOP_TOKENS:
            continue
        if len(tok) > 4 and tok.endswith("s"):
            tok = tok[:-1]  # crude FR/EN plural folding (variables -> variable)
        out.add(tok)
    return out


def ensure_question_concepts(quiz, questions: list[dict]) -> list[QuestionConcept]:
    """Map quiz questions to course concepts deterministically.

    Score by significant-token overlap between the question (text, explanation,
    source quote) and each concept (title weighted heavier than detail), with
    verbatim title matches always winning. Concepts with no meaningful overlap
    stay unmapped rather than guessing.
    """
    concepts = list(CourseConcept.objects.filter(course_id=quiz.course_id))
    profiles = [
        (_tokens(c.title), _tokens(f"{c.title} {c.detail}")) for c in concepts
    ]
    mappings = []
    for index, question in enumerate(questions or []):
        qtext = ((question.get("question") or "") + " " + (question.get("explanation") or "")).casefold()
        qtokens = _tokens(f"{question.get('question', '')} {question.get('explanation', '')} {question.get('source_quote', '')}")
        scored = []
        for concept, (title_tokens, all_tokens) in zip(concepts, profiles):
            title = (concept.title or "").strip().casefold()
            title_overlap = len(title_tokens & qtokens)
            score = 3 * title_overlap + len(all_tokens & qtokens)
            verbatim = bool(title and title in qtext)
            if verbatim or (title_overlap >= 1 and score >= 4) or score >= 8:
                scored.append((verbatim, score, concept))
        scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
        primary = scored[0][2] if scored else None
        supporting = [c for _, _, c in scored[1:3]]
        qhash = _hash_question(question)
        qc, _ = QuestionConcept.objects.get_or_create(
            quiz=quiz, question_index=index,
            defaults={"primary_concept": primary, "question_hash": qhash},
        )
        changed = []
        if qc.primary_concept_id != (primary.id if primary else None):
            qc.primary_concept = primary
            changed.append("primary_concept")
        if qc.question_hash != qhash:
            qc.question_hash = qhash
            changed.append("question_hash")
        if changed:
            qc.save(update_fields=changed)
        if supporting:
            qc.supporting_concepts.add(*[c for c in supporting if c.id != (primary.id if primary else None)])
        mappings.append(qc)
    return mappings


def compute_category(evidence_count: int, observed_correct: int) -> str:
    if evidence_count <= 0:
        return "unassessed"
    if evidence_count < 3:
        return "limited"
    pct = (observed_correct / evidence_count) * 100
    if pct < 60:
        return "needs_practice"
    if pct < 80:
        return "developing"
    return "consistent_recent_practice"


def _latest_distinct_evidence(user, concept) -> list[LearningEvidence]:
    rows = list(
        LearningEvidence.objects.filter(user=user, concept=concept)
        .select_related("attempt", "attempt__quiz")
        .order_by("-observed_at", "-id")
    )
    seen = set()
    latest = []
    for row in rows:
        if row.attempt_id is None:
            key = f"noattempt:{row.id}"
        else:
            key = _question_key(row.attempt.quiz_id, row.question_index)
        if key in seen:
            continue
        seen.add(key)
        latest.append(row)
        if len(latest) >= MAX_DISTINCT:
            break
    return latest


def recompute_mastery(user, concept) -> ConceptMastery:
    latest = _latest_distinct_evidence(user, concept)
    evidence_count = len(latest)
    observed_correct = sum(1 for row in latest if row.outcome == "correct")
    category = compute_category(evidence_count, observed_correct)
    mastery, _ = ConceptMastery.objects.get_or_create(
        user=user, concept=concept, evidence_version=ALGO,
        defaults={"evidence_count": 0, "observed_correct": 0, "category": "unassessed"},
    )
    changed = (
        mastery.evidence_count != evidence_count
        or mastery.observed_correct != observed_correct
        or mastery.category != category
    )
    if changed:
        mastery.evidence_count = evidence_count
        mastery.observed_correct = observed_correct
        mastery.category = category
        mastery.last_updated = timezone.now()
        mastery.save(update_fields=["evidence_count", "observed_correct", "category", "last_updated"])
        MasterySnapshot.objects.create(
            user=user,
            concept=concept,
            evidence_count=evidence_count,
            observed_correct=observed_correct,
            category=category,
            algorithm_version=ALGO,
            snapshot_of=timezone.now(),
        )
    return mastery


def record_quiz_evidence(*, user, quiz, attempt, answers: list[int], questions: list[dict]) -> dict:
    """Record immutable server-graded evidence for a submitted quiz attempt.
    Idempotent for the same attempt: existing evidence rows are not duplicated."""
    mappings = ensure_question_concepts(quiz, questions)
    affected_concepts = []
    created_count = 0
    with transaction.atomic():
        for index, question in enumerate(questions):
            if index >= len(answers):
                break
            qc = mappings[index] if index < len(mappings) else None
            concept = qc.primary_concept if qc else None
            if concept is None:
                continue
            outcome = "correct" if answers[index] == question.get("correct_index") else "incorrect"
            _, created = LearningEvidence.objects.get_or_create(
                user=user,
                concept=concept,
                attempt=attempt,
                question_index=index,
                defaults={
                    "outcome": outcome,
                    "evidence_conditions": "server_graded_quiz",
                    "algorithm_version": ALGO,
                    "observed_at": attempt.completed_at,
                },
            )
            if created:
                created_count += 1
                affected_concepts.append(concept)
        # Dedupe affected concepts
        seen = set()
        unique = []
        for c in affected_concepts:
            if c.id in seen:
                continue
            seen.add(c.id)
            unique.append(c)
        for concept in unique:
            recompute_mastery(user, concept)
    return {"created_evidence": created_count, "affected_concepts": len(seen)}


def weak_concept_titles(user, course) -> list[str]:
    """Titles of the student's weakest concepts in this course (shared knowledge layer)."""
    rows = (
        ConceptMastery.objects.filter(user=user, concept__course=course)
        .select_related("concept")
        .order_by("category", "observed_correct", "evidence_count")
    )
    # Weakest evidence first: needs_practice, then limited with some evidence.
    rank = {"needs_practice": 0, "limited": 1, "developing": 2}
    weak = [r for r in rows if r.category in ("needs_practice", "limited") and r.evidence_count > 0]
    weak.sort(key=lambda r: (rank.get(r.category, 3), r.observed_correct, r.evidence_count))
    titles, seen = [], set()
    for row in weak:
        if row.concept.title not in seen:
            seen.add(row.concept.title)
            titles.append(row.concept.title)
    return titles[:20]


def shared_learning_context(user, course) -> str:
    """Compact, server-built summary of everything already known about this
    student in this course (concepts, mastery, recent quiz scores, mistakes).

    Every AI feature receives this shared context (via its own dedicated key)
    so outputs build on prior work instead of re-deriving it. Returns "" when
    nothing is known yet. Never contains credentials or other users' data:
    every query is scoped to ``user`` and ``course`` (course already owner-checked).
    """
    from .models import MistakeCase, QuizAttempt

    lines = []
    mastery_rows = mastery_for_course(user, course)
    known = [r for r in mastery_rows if r["mastery"]["evidence_count"] > 0 or r["mastery"]["category"] != "unassessed"]
    if mastery_rows:
        parts = []
        for row in mastery_rows[:14]:
            m = row["mastery"]
            parts.append(
                f"{row['title']} (mastery: {m['category']}, evidence: {m['evidence_count']}, "
                f"correct: {m['observed_correct']})"
            )
        lines.append("Course concepts and mastery: " + "; ".join(parts))
    weak = weak_concept_titles(user, course)
    if weak:
        lines.append("Weak points to focus on: " + ", ".join(weak))
    attempts = (
        QuizAttempt.objects.filter(user=user, quiz__course=course)
        .order_by("-completed_at")[:3]
    )
    scores = [f"{a.correct}/{a.total}" for a in attempts if a.total]
    if scores:
        lines.append("Recent quiz scores (latest first): " + ", ".join(scores))
    from django.db.models import Q

    mistakes = (
        MistakeCase.objects.filter(user=user)
        .filter(Q(concept__course=course) | Q(originating_attempt__quiz__course=course))
        .order_by("-observed_at")[:3]
    )
    hyps = [(m.hypothesis or "").strip()[:140] for m in mistakes if (m.hypothesis or "").strip()]
    if hyps:
        lines.append("Recent diagnosed misconceptions (hypotheses): " + " | ".join(hyps))
    if not lines:
        return ""
    return "\n".join(lines)[:1800]


def mastery_for_course(user, course) -> list[dict]:
    rows = []
    for concept in CourseConcept.objects.filter(course=course).order_by("title"):
        mastery = ConceptMastery.objects.filter(user=user, concept=concept, evidence_version=ALGO).first()
        if mastery is None:
            mastery = ConceptMastery.objects.filter(user=user, concept=concept).order_by("-last_updated").first()
        rows.append({
            "concept_id": str(concept.id),
            "title": concept.title,
            "detail": concept.detail,
            "source_quote": concept.source_quote,
            "mastery": {
                "category": mastery.category if mastery else "unassessed",
                "evidence_count": mastery.evidence_count if mastery else 0,
                "observed_correct": mastery.observed_correct if mastery else 0,
                "algorithm_version": ALGO,
            },
        })
    return rows
