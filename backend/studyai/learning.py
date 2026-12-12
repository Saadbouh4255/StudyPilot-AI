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


def ensure_question_concepts(quiz, questions: list[dict]) -> list[QuestionConcept]:
    """Map quiz questions to course concepts deterministically (keyword/title match).
    Creates/updates QuestionConcept rows; does not guess when no concept matches."""
    concepts = list(CourseConcept.objects.filter(course_id=quiz.course_id))
    mappings = []
    for index, question in enumerate(questions or []):
        qtext = ((question.get("question") or "") + " " + (question.get("explanation") or "")).casefold()
        primary = None
        supporting = []
        for concept in concepts:
            title = (concept.title or "").strip().casefold()
            if title and title in qtext:
                if primary is None:
                    primary = concept
                else:
                    supporting.append(concept)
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
