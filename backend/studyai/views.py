import hashlib
import io
import logging
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid

from django.http import JsonResponse
from django.db import IntegrityError
from django.db import connection
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from pypdf import PdfReader

from .groq import GroqError, get_service
from .course_processing import SECTION_CHARS, course_context, course_sections
from django.db import transaction
from .models import (
    Course, Quiz, QuizAttempt, QuizGenerationJob, TutorMessage, TutorAttachment,
    CourseConcept, ConceptRelation, LearningEvidence, ConceptMastery,
    MistakeCase, MistakeObservation, TeachBackSession, TeachBackTurn,
    ExamPlan, ExamPlanTask, OfflinePack, OfflineAttemptReceipt, RecommendationCache,
)
from .document_extraction import (
    MAX_FILE_BYTES, DocumentError, detect_format, extract_document,
    ocr_available, supported_details,
)
from .premium import authenticated, award, owned_course, profile_for, public_questions
from .workflows import MAX_COURSE_CHARS, MAX_DOCUMENT_CHARS, LANGUAGES, run_smart_plan, run_task, detect_course_language
from .global_tutor import retrieve_library_passages
from .tutor_intent import detect_social_reply, is_course_relevant
from .web_search import needs_web_search, search_web


def _error(code, message, status, details=None):
    payload = {"code": code, "message": message}
    if details:
        payload["details"] = details
    return JsonResponse({"error": payload}, status=status)


def _document_error_response(exc):
    """Map a DocumentError to an HTTP response. The frontend localizes by
    ``code``; ``message`` here is the English log/fallback wording."""
    status = {
        "unsupported_format": 400, "file_too_large": 413, "document_too_large": 413,
        "corrupted_document": 400, "protected_document": 400,
        "empty_document": 400, "unreadable_document": 400,
        "ocr_unavailable": 400, "google_not_configured": 400,
        "google_import_failed": 502, "missing_file": 400,
    }.get(exc.code, 400)
    return _error(exc.code, exc.message, status, exc.details or supported_details())


def _course_progress(course):
    return {
        "course_id": str(course.id), "status": course.analysis_state,
        "progress": course.analysis_progress, "total": course.analysis_total,
        "message": course.analysis_error,
        "retry_after": max(0, math.ceil((course.analysis_retry_at - timezone.now()).total_seconds()))
        if course.analysis_state == "queued" else 0,
        "error_code": getattr(course, "analysis_error_code", ""),
        "format": getattr(course, "source_format", "pdf"),
    }


@require_GET
def models_list(request):
    """OpenAI-compatible model listing for external endpoint checkers.

    Some local tools probe ``GET /v1/models`` on this port every ~30s. Listing
    the configured model(s) here (no provider call) answers them correctly;
    real provider failures still surface via Groq verification in the API.
    """
    from django.conf import settings as dj_settings

    model_ids = []
    for value in [getattr(dj_settings, "GROQ_MODEL", "")] + list(
        (getattr(dj_settings, "GROQ_FEATURE_MODELS", {}) or {}).values()
    ):
        if value and value not in model_ids:
            model_ids.append(value)
    return JsonResponse({
        "object": "list",
        "data": [{"id": m, "object": "model", "created": 0, "owned_by": "studypilot"} for m in model_ids],
    })


@require_http_methods(["GET", "HEAD"])
def health_ping(request):
    """Keep-alive / readiness ping for external monitors and the frontend
    connecting probe: no DB, no auth, no AI calls, never cached."""
    response = JsonResponse({"status": "ok"})
    response["Cache-Control"] = "no-store, max-age=0"
    response["Pragma"] = "no-cache"
    return response


@require_GET
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


@require_GET
def status(request):
    # Report per-feature configuration (booleans only — never key values).
    from django.conf import settings as dj_settings

    from .groq import FEATURE_ENV_VARS

    def _feature_configured(feature):
        # A feature is configured when ANY routed provider candidate has
        # credentials (Groq feature key, Gemini key, or OpenRouter key).
        # AIRouter has no demo_mode of its own — check its candidates.
        svc = get_service(feature)
        candidates = getattr(svc, "candidates", None)
        if isinstance(candidates, (list, tuple)) and candidates:
            for candidate in candidates:
                if hasattr(candidate, "demo_mode"):
                    if not candidate.demo_mode:
                        return True
                elif getattr(candidate, "key", ""):
                    return True
            return False
        return not svc.demo_mode

    features = {}
    for feature in FEATURE_ENV_VARS:
        try:
            features[feature] = _feature_configured(feature)
        except Exception:
            features[feature] = False
    model_configured = any(
        str(getattr(dj_settings, name, "") or "").strip()
        for name in ("GROQ_MODEL", "GEMINI_MODELS", "OPENROUTER_MODELS"))
    configured_count = sum(1 for v in features.values() if v)
    if configured_count == 0:
        mode = "demonstration"
        message = "Demonstration mode: AI credentials are missing; AI features are unavailable."
    elif not model_configured:
        mode = "configuration_error"
        message = "AI is unavailable: configure a model on the server."
    elif configured_count < len(features):
        mode = "partial"
        message = "Some AI features are configured; unconfigured features return a clear server error."
    else:
        mode = "live"
        message = "AI providers are configured; requests will be routed across them."
    return JsonResponse({
        "mode": mode,
        "message": message,
        "features": features,
    })


QUIZ_DIFFICULTIES = {"easy", "medium", "hard", "mixed"}
QUIZ_COVERAGES = {"entire_course", "concepts", "weak_points"}
MAX_QUESTIONS = 50
SYNC_QUIZ_LIMIT = 5  # larger requests run as background jobs with visible progress


def _known_concept_titles(course):
    titles = set(CourseConcept.objects.filter(course=course).values_list("title", flat=True))
    analysis = course.analysis or {}
    for item in analysis.get("concepts", []) if isinstance(analysis, dict) else []:
        if isinstance(item, dict) and item.get("title"):
            titles.add(item["title"])
    return titles


def _known_topic_titles(course):
    titles = []
    analysis = course.analysis or {}
    if isinstance(analysis, dict):
        titles += [c.get("title") for c in analysis.get("concepts", []) if isinstance(c, dict) and c.get("title")]
        titles += [d.get("term") for d in analysis.get("key_definitions", []) if isinstance(d, dict) and d.get("term")]
    titles += list(CourseConcept.objects.filter(course=course).order_by("title").values_list("title", flat=True))
    return list(dict.fromkeys(titles))


def _smart_fallback_count(course):
    """Content-derived fallback (only if the AI plan is unusable): one
    question per distinct examinable unit already extracted for the course
    (concepts + definitions + revision notes), bounded by the product max."""
    analysis = course.analysis or {}
    if not isinstance(analysis, dict):
        return 10
    units = (
        len(_known_topic_titles(course))
        + len(analysis.get("revision_notes") or [])
    )
    return max(5, min(20, units)) if units else 10


def _smart_plan(course, course_text, language):
    """AI-planned Smart Quiz config; falls back to the content heuristic
    count when the planner returns nothing usable. Quota errors propagate
    so the caller surfaces the accurate retry time."""
    titles = _known_topic_titles(course)
    # The planner only chooses a count and topics: the saved analysis
    # summary plus a 4,000-char sample carry the same signal as the full
    # 10,000-char context for a fraction of the input tokens (the full
    # text is sent again by the generation batches themselves).
    analysis = course.analysis if isinstance(getattr(course, "analysis", None), dict) else {}
    compact_parts = [str(analysis.get("summary") or "").strip(), (course_text or "")[:4000]]
    compact_text = "\n".join(p for p in compact_parts if p.strip()) or course_text
    try:
        plan = run_smart_plan(
            compact_text, language, service=get_service("quiz", priority=0), known_titles=titles,
        )
        count = plan["question_count"]
        topics = plan.get("topics") or titles
    except GroqError as exc:
        if exc.code in ("rate_limited", "quota_deferred"):
            raise
        count, topics = _smart_fallback_count(course), titles
    except Exception:
        count, topics = _smart_fallback_count(course), titles
    suffix = "Difficulty: mixed. Coverage: entire_course."
    if topics:
        suffix += " Focus topics: " + ", ".join(topics[:20]) + "."
    return count, "mixed", "entire_course", topics, suffix


def _parse_quiz_config(data, kind, course, user):
    """Validate quiz-generation options; return (count, difficulty, coverage, titles, details_suffix)."""
    from .learning import weak_concept_titles

    difficulty = data.get("difficulty", "mixed")
    if difficulty not in QUIZ_DIFFICULTIES:
        raise ValueError("difficulty must be easy, medium, hard, or mixed")
    coverage = data.get("coverage", "weak_points" if kind == "corrective_practice" else "entire_course")
    if coverage not in QUIZ_COVERAGES:
        raise ValueError("coverage must be entire_course, concepts, or weak_points")
    if "question_count" in data and data.get("question_count") is not None:
        count = data["question_count"]
        if isinstance(count, bool) or not isinstance(count, int) or count < 1 or count > MAX_QUESTIONS:
            raise ValueError(f"question_count must be between 1 and {MAX_QUESTIONS}")
    else:
        count = 4 if kind == "corrective_practice" else None
    titles = []
    if coverage == "concepts":
        requested = data.get("concepts")
        if not isinstance(requested, list) or not requested or len(requested) > 20 \
                or any(not isinstance(t, str) or not t.strip() or len(t) > 200 for t in requested):
            raise ValueError("concepts must be a list of 1-20 concept titles")
        known = _known_concept_titles(course)
        titles = [t.strip() for t in requested if t.strip() in known]
        if not titles:
            raise ValueError("None of the selected concepts exist in this course")
    elif coverage == "weak_points":
        titles = weak_concept_titles(user, course)
    suffix_parts = [f"Difficulty: {difficulty}.", f"Coverage: {coverage}."]
    if titles:
        suffix_parts.append("Focus concepts: " + ", ".join(titles) + ".")
    return count, difficulty, coverage, titles, " ".join(suffix_parts)


def _job_payload(job):
    payload = {
        "job_id": str(job.id), "status": job.status,
        "requested_count": job.requested_count, "generated_count": job.generated_count,
        "difficulty": job.difficulty, "coverage": job.coverage, "smart": bool(job.smart),
        "progress": round((job.generated_count / job.requested_count) * 100) if job.requested_count else 0,
        "error": job.error or None,
        "retry_at": job.retry_at.isoformat() if job.retry_at else None,
        "next_attempt_in": max(0, math.ceil((job.retry_at - timezone.now()).total_seconds()))
        if job.retry_at and job.status == "queued" else 0,
        "cancellable": job.status in ("queued", "processing"),
        "resumable": job.status in ("cancelled", "failed") and job.generated_count < job.requested_count,
        # Lets the frontend anchor the 60s Smart deadline to the job's
        # real start, surviving navigation away/back (no timer reset).
        "created_at": job.created_at.isoformat() if job.created_at else None,
    }
    if job.status == "ready" and job.quiz_id:
        payload["quiz_id"] = str(job.quiz_id)
        payload["questions"] = public_questions(list(job.quiz.questions))
    return payload


def _recommendations_fingerprint(user, course, language, kind="recommendations"):
    """Hash of every input that should invalidate cached recommendations."""
    attempts = list(
        QuizAttempt.objects.filter(user=user, quiz__course=course)
        .order_by("id").values("id", "answers", "correct", "total")
    )
    evidence = LearningEvidence.objects.filter(user=user, concept__course=course)
    profile = profile_for(user)
    payload = {
        "course_hash": course.content_hash,
        "analysis": course.analysis or {},
        "attempts": attempts,
        "evidence_count": evidence.count(),
        "evidence_max_id": evidence.order_by("-id").values_list("id", flat=True).first(),
        "goals": profile.goals, "study_minutes": profile.study_minutes,
        "language": language or "", "kind": kind,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


# --- In-flight deduplication for progress generations ---------------------
# A progress POST (weaknesses/recommendations/study_plan) runs synchronously
# for tens of seconds, and with ``regenerate: true`` it deliberately bypasses
# the cache. Without deduplication, a duplicate submission (double-click,
# returning to the page while the first request is still running, refresh,
# second tab) would burn a second provider call for identical inputs. The
# first caller claims the flight below; later identical callers wait for the
# freshly written cache row instead of generating again.
_PROGRESS_INFLIGHT = {}
_PROGRESS_INFLIGHT_GUARD = threading.Lock()
_PROGRESS_INFLIGHT_TTL_SECONDS = 300
_PROGRESS_WAIT_SECONDS = 180


def _progress_flight_key(user, course, kind, language, fingerprint):
    return (str(user.id), str(course.id), kind, language or "", fingerprint)


def _claim_progress_flight(key):
    """Claim a generation flight. Returns (claimed, started_at)."""
    now = timezone.now()
    with _PROGRESS_INFLIGHT_GUARD:
        entry = _PROGRESS_INFLIGHT.get(key)
        if entry is not None and (now - entry).total_seconds() < _PROGRESS_INFLIGHT_TTL_SECONDS:
            return False, entry
        _PROGRESS_INFLIGHT[key] = now
        return True, now


def _release_progress_flight(key, started_at):
    with _PROGRESS_INFLIGHT_GUARD:
        if _PROGRESS_INFLIGHT.get(key) == started_at:
            _PROGRESS_INFLIGHT.pop(key, None)


def _flight_still_active(key, started_at):
    with _PROGRESS_INFLIGHT_GUARD:
        entry = _PROGRESS_INFLIGHT.get(key)
    if entry is None or entry != started_at:
        return False
    return (timezone.now() - entry).total_seconds() < _PROGRESS_INFLIGHT_TTL_SECONDS


def _wait_for_progress_flight(key, started_at, user, course, kind, fingerprint):
    """Poll for the cache row written by the owning generation.

    Returns the fresh cache row, or None when the flight ended without one
    (owner failed / timed out) so the caller can generate itself.
    """
    deadline = time.monotonic() + _PROGRESS_WAIT_SECONDS
    while time.monotonic() < deadline:
        cached = RecommendationCache.objects.filter(
            user=user, course=course, kind=kind, fingerprint=fingerprint).first()
        if cached is not None and cached.updated_at >= started_at:
            return cached
        if not _flight_still_active(key, started_at):
            return None
        time.sleep(0.5)
    return None


def _compact_progress_context(user, course):
    """Relevant mistakes, mastery and saved analysis only — never the full course."""
    from .learning import weak_concept_titles

    analysis = course.analysis if isinstance(course.analysis, dict) else {}
    lines = [f"Course: {course.title}"]
    if isinstance(analysis.get("summary"), str) and analysis["summary"].strip():
        lines.append(f"Summary: {analysis['summary'].strip()[:700]}")
    weak = weak_concept_titles(user, course)
    if weak:
        lines.append("Weak concepts: " + ", ".join(weak[:12]))
    attempts = list(
        QuizAttempt.objects.filter(user=user, quiz__course=course)
        .select_related("quiz").order_by("-completed_at")[:3]
    )
    if attempts:
        lines.append("Recent attempts: " + ", ".join(
            f"{a.correct}/{a.total}" for a in attempts if a.total))
        wrong_questions = []
        for attempt in attempts:
            answers = attempt.answers or []
            for index, question in enumerate(attempt.quiz.questions or []):
                if (isinstance(question, dict) and len(wrong_questions) < 12
                        and index < len(answers)
                        and answers[index] != question.get("correct_index")):
                    wrong_questions.append(str(question.get("question", ""))[:140])
        if wrong_questions:
            lines.append("Wrong questions: " + " | ".join(wrong_questions))
    for item in (analysis.get("concepts") or [])[:8]:
        if isinstance(item, dict) and item.get("title"):
            lines.append(
                f"Concept: {item['title']} — {item.get('detail', '')} "
                f"Source: {item.get('source_quote', '')}")
    for item in (analysis.get("key_definitions") or [])[:10]:
        if isinstance(item, dict) and item.get("term"):
            lines.append(
                f"Definition: {item['term']} — {item.get('definition', '')} "
                f"Source: {item.get('source_quote', '')}")
    for item in (analysis.get("revision_notes") or [])[:8]:
        if isinstance(item, dict) and item.get("title"):
            lines.append(
                f"Revision note: {item['title']} — {item.get('detail', '')} "
                f"Source: {item.get('source_quote', '')}")
    brief = "\n".join(lines)
    if len(brief) < 200:
        brief = course_context(course, "recommendations", "")[:3500]
    return brief[:3500]


def _execute(request, kind, course_text=None, course_title=None, force_async=False, source_format="pdf"):
    if request.content_type != "application/json" and course_text is None:
        return _error("invalid_input", "Send a JSON body.", 400)
    progress_flight_key = None
    progress_flight_start = None
    try:
        data = json.loads(request.body) if course_text is None else {
            "language": request.POST.get("language", profile_for(request.user).language)
        }
        if not isinstance(data, dict):
            raise ValueError("The request must be an object")
        details = data.get("details", "")
        if not isinstance(details, str):
            raise ValueError("details must be text")
        if kind in ("weaknesses", "study_plan", "recommendations") and not details.strip():
            raise ValueError("details are required (e.g. quiz results or learning progress)")
        if kind != "analysis":
            try:
                course = owned_course(request.user, uuid.UUID(data["course_id"]))
            except (KeyError, ValueError, TypeError):
                course = None
            if course is None:
                return _error("invalid_input", "Provide a valid course_id from course analysis.", 400)
            if course.analysis_state != "ready":
                return _error("course_not_ready", "This course is still being analyzed. Check its progress.", 409)
            course_text = (
                _compact_progress_context(request.user, course)
                if kind in ("recommendations", "weaknesses", "study_plan")
                else course_context(course, kind, details)
            )
        else:
            course_text = course_text if course_text is not None else data.get("course_text")
            if not isinstance(course_text, str) or not course_text.strip() or len(course_text) > MAX_DOCUMENT_CHARS:
                raise ValueError(
                    f"Course text must contain 1 to {MAX_DOCUMENT_CHARS:,} characters."
                )
            course_title = course_title or data.get("title", "Untitled course")
            if not isinstance(course_title, str) or not course_title.strip() or len(course_title) > 180:
                raise ValueError("Course title must contain 1–180 characters.")
            content_hash = hashlib.sha256(course_text.strip().encode()).hexdigest()
            existing = Course.objects.filter(owner=request.user, content_hash=content_hash).first()
            if existing:
                if existing.analysis_state != "ready":
                    return JsonResponse(_course_progress(existing), status=202)
                return JsonResponse({**existing.analysis, "course_id": str(existing.id), "already_exists": True})
        language = data.get("language", profile_for(request.user).language)
        if language != "auto" and language not in LANGUAGES:
            raise ValueError("language must be en, fr, ar, or auto")
        if language == "auto":
            language = detect_course_language(course_text, profile_for(request.user).language)
        if kind == "analysis" and (force_async or len(course_text) > MAX_COURSE_CHARS):
            try:
                course = Course.objects.create(
                    owner=request.user, title=course_title.strip(), content=course_text,
                    content_hash=content_hash, language=language, analysis_state="queued",
                    analysis_progress=0, analysis_total=len(course_sections(course_text)),
                    analysis_chunk_chars=SECTION_CHARS,
                    source_format=source_format or "pdf",
                )
            except IntegrityError:
                course = Course.objects.get(owner=request.user, content_hash=content_hash)
            return JsonResponse(_course_progress(course), status=202)
        shared_context = None
        quiz_count = None
        quiz_difficulty = "mixed"
        quiz_coverage = "entire_course"
        quiz_plan_titles = []
        corrective_link = None
        if kind != "analysis":
            from .learning import shared_learning_context

            shared_context = shared_learning_context(request.user, course) or None
        recommendation_fingerprint = None
        if kind in ("recommendations", "weaknesses", "study_plan"):
            # Personalized progress features need only progress evidence, not
            # a full course dump: cap details and shared context for all, and
            # reuse cached results while the learning data is unchanged.
            details = details[:1800]
            shared_context = (shared_context or "")[:1200] or None
            recommendation_fingerprint = _recommendations_fingerprint(
                request.user, course, language, kind)
            if not data.get("regenerate"):
                cached = RecommendationCache.objects.filter(
                    user=request.user, course=course, kind=kind,
                    fingerprint=recommendation_fingerprint).first()
                if cached is not None:
                    return JsonResponse({
                        "items": cached.items, "cached": True,
                        "generated_at": cached.updated_at.isoformat(),
                        "course_id": str(course.id), "language": language, "kind": kind,
                    })
            # Deduplicate identical in-flight generations (also for
            # regenerate, which skips the cache hit above): wait for the
            # owning request's fresh cache row instead of a second
            # provider call.
            flight_key = _progress_flight_key(
                request.user, course, kind, language, recommendation_fingerprint)
            claimed, flight_start = _claim_progress_flight(flight_key)
            if not claimed:
                deduped = _wait_for_progress_flight(
                    flight_key, flight_start, request.user, course, kind,
                    recommendation_fingerprint)
                if deduped is not None:
                    return JsonResponse({
                        "items": deduped.items, "cached": True, "deduplicated": True,
                        "generated_at": deduped.updated_at.isoformat(),
                        "course_id": str(course.id), "language": language, "kind": kind,
                    })
                claimed, flight_start = _claim_progress_flight(flight_key)
            if claimed:
                progress_flight_key, progress_flight_start = flight_key, flight_start
        if kind == "quiz":
            # Never duplicate an active generation for the same course: the
            # quiz tab auto-generates on mount, so re-entering it while a job
            # is queued/processing must resume that job (and must not burn a
            # smart-plan request or quota on a second job). Cancel the active
            # job first to start a different quiz.
            active_job = QuizGenerationJob.objects.filter(
                owner=request.user, course=course, status__in=("queued", "processing"),
            ).order_by("-created_at").first()
            if active_job is not None:
                return JsonResponse(_job_payload(active_job), status=202)
            if data.get("smart") is True:
                # Re-entering the quiz tab after a cancel/failure: resume the
                # saved job (its generated questions are kept) instead of
                # burning a smart-plan call on a duplicate generation.
                resumable_job = QuizGenerationJob.objects.filter(
                    owner=request.user, course=course, status__in=("cancelled", "failed"),
                ).order_by("-created_at").first()
                if resumable_job is not None and resumable_job.generated_count < resumable_job.requested_count:
                    resumable_job.status = "queued"
                    resumable_job.error = ""
                    resumable_job.retry_at = timezone.now()
                    resumable_job.save(update_fields=["status", "error", "retry_at", "updated_at"])
                    return JsonResponse(_job_payload(resumable_job), status=202)
        if kind in ("quiz", "corrective_practice"):
            if kind == "quiz" and data.get("smart") is True:
                # AI decides count + topics from the actual course content.
                quiz_count, quiz_difficulty, quiz_coverage, quiz_titles, suffix = _smart_plan(
                    course, course_text, language,
                )
            else:
                quiz_count, quiz_difficulty, quiz_coverage, quiz_titles, suffix = _parse_quiz_config(
                    data, kind, course, request.user
                )
            # Pre-planned coverage: selected/weak/AI-planned titles, else the course's own concepts.
            quiz_plan_titles = quiz_titles or [
                c.get("title") for c in (course.analysis or {}).get("concepts", [])
                if isinstance(c, dict) and c.get("title")
            ][:12]
            details = (f"{details}\n{suffix}".strip() if details else suffix)[:3900]
            if kind == "quiz" and quiz_count and quiz_count > SYNC_QUIZ_LIMIT:
                job = QuizGenerationJob.objects.create(
                    owner=request.user, course=course, requested_count=quiz_count,
                    difficulty=quiz_difficulty, coverage=quiz_coverage, concepts=quiz_titles,
                    details=details, language=language, smart=data.get("smart") is True,
                )
                return JsonResponse(_job_payload(job), status=202)
        history_value = data.get("history")
        if kind == "corrective_practice":
            # Validate the original-mistake link BEFORE any provider call:
            # an invalid link must not burn a generation.
            corrective_link = _resolve_corrective_link(request.user, course, data)
        if kind == "teach_back":
            history_value = _teachback_history(
                _resolve_teachback_session(request.user, data.get("session_id")), history_value)
        result = run_task(
            kind, course_text, language,
            details=details, history=history_value,
            # Small synchronous quizzes are user-waiting (interactive priority);
            # large ones take the background-job path above and never reach here.
            # Synchronous user-waiting requests (small quizzes, Knowledge
            # DNA) run at interactive priority: with background priority
            # their reserve+estimate can exceed the whole per-minute
            # bucket and stall for the 600s starvation guard (the DNA
            # hang). Background workers pass their own service instead.
            service=get_service(kind, priority=0 if kind == "knowledge_dna" or (kind == "quiz" and (quiz_count is None or quiz_count <= SYNC_QUIZ_LIMIT)) else None),
            shared_context=shared_context, question_count=quiz_count,
            difficulty=quiz_difficulty, coverage=quiz_coverage,
            concepts=quiz_plan_titles or None,
        )
        if kind == "analysis":
            try:
                course = Course.objects.create(owner=request.user, title=course_title.strip(),
                                               content=course_text, content_hash=content_hash,
                                               language=language, analysis=result,
                                               source_format=source_format or "pdf")
            except IntegrityError:
                course = Course.objects.get(owner=request.user, content_hash=content_hash)
                return JsonResponse({**course.analysis, "course_id": str(course.id), "already_exists": True})
            award(request.user, f"course:{course.id}", 20)
            result["course_id"] = str(course.id)
        elif kind == "knowledge_dna":
            concepts_data = result.get("concepts", [])
            prerequisites_data = result.get("prerequisites", [])
            # course is already resolved/owned above; persist against it only.
            concept_ids = []
            for concept in concepts_data:
                from hashlib import sha256 as _sha256
                stable_key = _sha256(f"{course.content_hash}:{concept.get('title','')}".encode()).hexdigest()[:32]
                cc, created = CourseConcept.objects.get_or_create(
                    course=course,
                    source_version=course.content_hash,
                    stable_key=stable_key,
                    defaults={
                        "title": concept.get("title", "")[:200],
                        "detail": concept.get("detail", ""),
                        "source_quote": concept.get("source_quote", ""),
                        "extraction_prompt_version": "knowledge_dna-policy-v1.0",
                    }
                )
                if not created:
                    cc.detail = concept.get("detail", cc.detail)
                    cc.source_quote = concept.get("source_quote", cc.source_quote)
                    cc.extraction_prompt_version = "knowledge_dna-policy-v1.0"
                    cc.save(update_fields=["detail", "source_quote", "extraction_prompt_version"])
                concept_ids.append(cc.id)
                ConceptMastery.objects.get_or_create(
                    user=request.user, concept=cc, evidence_version="evidence-policy-v1.0",
                    defaults={"evidence_count": 0, "observed_correct": 0, "category": "unassessed"}
                )
            for prereq in prerequisites_data:
                from_concept = CourseConcept.objects.filter(course=course, title=prereq.get("from")).first()
                to_concept = CourseConcept.objects.filter(course=course, title=prereq.get("to")).first()
                if from_concept and to_concept and from_concept.id != to_concept.id:
                    ConceptRelation.objects.get_or_create(
                        from_concept=from_concept, to_concept=to_concept,
                        relation_type=prereq.get("type", "prerequisite"),
                        defaults={"supporting_source_quotes": [prereq.get("source_quote", "")] if prereq.get("source_quote") else [], "status": "proposed"}
                    )
            result["concept_count"] = len(concept_ids)
            result["prerequisite_count"] = len(prerequisites_data)
            result["course_id"] = str(course.id)
        elif kind == "mistake_diagnosis":
            mistake_data = (result.get("mistake") or [{}])[0]
            misconceptions_data = result.get("misconceptions", [])
            correct_option = result.get("correct_option")
            mo = MistakeCase.objects.create(
                user=request.user,
                concept=None,
                originating_attempt=None,
                question_index=None,
                hypothesis=str((misconceptions_data[0].get("detail") if misconceptions_data else mistake_data.get("explanation", "")))[:500],
                confidence="low",
                supporting_quotes=[m.get("source_quote", "") for m in misconceptions_data if isinstance(m, dict) and m.get("source_quote")],
                observed_at=timezone.now(),
                resolution="Provisional hypothesis only. Verify with a server-graded corrective question.",
            )
            MistakeObservation.objects.create(
                case=mo, attempt=None, question_index=None,
                selected_option=None, is_correct=False,
            )
            result["mistake_case_id"] = str(mo.id)
            result["misconception_count"] = len(misconceptions_data)
            result["correct_option"] = correct_option
            result["provisional"] = True
        elif kind == "exam_rescue":
            tasks_data = result.get("tasks", [])
            available_minutes = int(result.get("available_minutes") or 60)
            exam_at_raw = result.get("exam_at")
            tz_name = result.get("timezone", "UTC")
            from datetime import datetime
            if isinstance(exam_at_raw, str) and 'T' in exam_at_raw:
                parsed_exam_at = datetime.fromisoformat(exam_at_raw.replace('Z', '+00:00'))
                if timezone.is_naive(parsed_exam_at):
                    parsed_exam_at = timezone.make_aware(parsed_exam_at)
            else:
                parsed_exam_at = timezone.now()
            exam_plan = ExamPlan.objects.create(
                owner=request.user,
                title=f"Exam rescue: {course.title}"[:200],
                exam_at=parsed_exam_at,
                timezone=tz_name,
                available_minutes=available_minutes,
                status="active",
            )
            exam_plan.selected_courses.add(course)
            remaining_minutes = available_minutes
            for task_data in tasks_data:
                duration = max(0, min(int(task_data.get("duration_minutes", 30) or 30), remaining_minutes))
                if duration == 0 and remaining_minutes <= 0:
                    break
                task_type = task_data.get("task_type", "review")
                if task_type not in {"review", "quiz", "teach_back", "rest"}:
                    task_type = "review"
                ExamPlanTask.objects.create(
                    plan=exam_plan,
                    course=course if task_type in ("review", "teach_back", "quiz") else None,
                    concept=None,
                    task_type=task_type,
                    duration_minutes=duration,
                    status="pending",
                )
                remaining_minutes -= duration
            result["exam_plan_id"] = str(exam_plan.id)
            result["available_minutes"] = available_minutes
            result["remaining_minutes"] = max(0, remaining_minutes)
            result["exam_at"] = exam_plan.exam_at.isoformat()
            result["timezone"] = tz_name
            result["tasks"] = [{"task_type": t.task_type, "duration_minutes": t.duration_minutes, "status": t.status, "detail": (tasks_data[i].get("detail", "") if i < len(tasks_data) else "")} for i, t in enumerate(exam_plan.tasks.order_by("created_at"))]
        elif kind == "offline_study_pack":
            material_types = result.get("material_types", []) or ["summary", "notes", "quiz"]
            pack_name = result.get("pack_name", "Offline Study Pack")
            source_hash = hashlib.sha256(f"{request.user.id}:{course.id}:{sorted(material_types)}:{course.content_hash}".encode()).hexdigest()
            pack = OfflinePack.objects.create(
                owner=request.user,
                manifest_version="offline-policy-v1.0",
                source_hash=source_hash,
                selected_material_types=material_types,
                expires_at=timezone.now() + timezone.timedelta(days=14),
                revoked=False,
            )
            result["pack_id"] = str(pack.id)
            result["pack_name"] = pack_name
            result["material_types"] = pack.selected_material_types
            result["revoked"] = pack.revoked
            result["expires_at"] = pack.expires_at.isoformat() if pack.expires_at else None
        elif kind in ("quiz", "corrective_practice"):
            link_fields = {}
            if corrective_link is not None:
                link_fields = {
                    "corrective_origin_attempt": corrective_link["attempt"],
                    "corrective_question_index": corrective_link["question_index"],
                    "corrective_mistake_case": corrective_link["case"],
                }
            created_quiz = Quiz.objects.create(
                course=course, questions=result["questions"], **link_fields)
            result["quiz_id"] = str(created_quiz.id)
            if corrective_link is not None:
                result["corrective_for"] = {
                    "attempt_id": str(corrective_link["attempt"].id),
                    "question_index": corrective_link["question_index"],
                    "mistake_case_id": str(corrective_link["case"].id) if corrective_link["case"] else None,
                }
            result["questions"] = public_questions(result["questions"])
            if data.get("smart") is True:
                result["smart"] = True
                result["question_count"] = quiz_count
                result["difficulty"] = quiz_difficulty
                result["coverage"] = quiz_coverage
        elif kind in ("recommendations", "weaknesses", "study_plan"):
            result["cached"] = False
            result["course_id"] = str(course.id)
            result["kind"] = kind
            if recommendation_fingerprint:
                RecommendationCache.objects.update_or_create(
                    user=request.user, course=course, kind=kind, fingerprint=recommendation_fingerprint,
                    defaults={"items": result.get("items", []), "language": language})
            if progress_flight_key is not None:
                _release_progress_flight(progress_flight_key, progress_flight_start)
                progress_flight_key = None
        elif kind == "tutor":
            TutorMessage.objects.create(course=course, user=request.user, question=details,
                                        answer=result["answer"], source_quote=result["source_quote"])
        elif kind == "teach_back":
            session_id = request.POST.get("session_id") if hasattr(request, 'POST') else None
            try:
                payload = json.loads(request.body.decode("utf-8")) if request.body else {}
            except Exception:
                payload = {}
            session_id = payload.get("session_id")
            session = None
            if session_id:
                session = TeachBackSession.objects.filter(id=session_id, user=request.user).first()
            if session is None:
                session = TeachBackSession.objects.create(user=request.user, course=course, language=language, state="active", turn_count=0)
            turn_number = (session.turn_records.last().turn_number + 1) if session.turn_records.exists() else 1
            TeachBackTurn.objects.create(session=session, turn_number=turn_number, role="student", content=details, source_quotes=[])
            TeachBackTurn.objects.create(session=session, turn_number=turn_number, role="ai", content=result.get("answer", ""), source_quotes=[result.get("source_quote", "")] if result.get("source_quote") else [], feedback=result.get("feedback", ""), follow_up_question=result.get("follow_up_question", ""))
            session.turn_count = session.turn_records.filter(role="student").count()
            evaluation = {"feedback": result.get("feedback", ""), "follow_up_question": result.get("follow_up_question", ""), "provisional": True}
            session.evaluation = json.dumps(evaluation, ensure_ascii=False)
            session.save(update_fields=["turn_count", "evaluation", "updated_at"] if hasattr(session, "updated_at") else ["turn_count", "evaluation"])
            result["session_id"] = str(session.id)
            result["turn_count"] = session.turn_count
            result["evaluation"] = evaluation
        return JsonResponse(result)
    except (ValueError, TypeError, UnicodeDecodeError) as exc:
        if progress_flight_key is not None:
            _release_progress_flight(progress_flight_key, progress_flight_start)
        return _error("invalid_input", str(exc), 400)
    except GroqError as exc:
        if progress_flight_key is not None:
            _release_progress_flight(progress_flight_key, progress_flight_start)
        response = JsonResponse({"error": {
            "code": exc.code, "message": str(exc),
            **({"retry_after": exc.retry_after} if exc.retry_after is not None else {}),
            **({"kind": exc.rate_limit_kind} if getattr(exc, "rate_limit_kind", None) else {}),
        }}, status=exc.status)
        if exc.retry_after is not None:
            response["Retry-After"] = str(exc.retry_after)
        return response


@require_GET
@authenticated
def course_knowledge_dna(request, course_id):
    course = owned_course(request.user, course_id)
    concepts = []
    for concept in CourseConcept.objects.filter(course=course).order_by("title"):
        mastery = ConceptMastery.objects.filter(user=request.user, concept=concept).order_by("-last_updated").first()
        relations = list(ConceptRelation.objects.filter(from_concept=concept).select_related("to_concept").values(
            "to_concept_id", "relation_type", "status", "to_concept__title"))
        concepts.append({
            "id": str(concept.id),
            "title": concept.title,
            "detail": concept.detail,
            "source_quote": concept.source_quote,
            "mastery": {
                "category": mastery.category if mastery else "unassessed",
                "evidence_count": mastery.evidence_count if mastery else 0,
                "observed_correct": mastery.observed_correct if mastery else 0,
            },
            "relations": [{"to": str(r["to_concept_id"]), "to_title": r["to_concept__title"], "type": r["relation_type"], "status": r["status"]} for r in relations],
        })
    return JsonResponse({"course_id": str(course.id), "concepts": concepts})


@require_POST
@authenticated
def knowledge_dna(request):
    if request.content_type == "application/json":
        return _execute(request, "knowledge_dna")
    return _error("invalid_input", "Send a JSON body.", 400)


_MISTAKE_STOPWORDS = {
    "the", "and", "for", "with", "what", "which", "when", "where", "how", "are", "does", "that", "this",
    "les", "des", "une", "est", "dans", "pour", "que", "qui", "sur", "avec", "aux", "par", "pas",
    "في", "من", "إلى", "على", "أن", "ما", "هو", "هي",
}


def _mistake_tokens(*values):
    tokens = set()
    for value in values:
        if isinstance(value, str):
            tokens.update(token for token in re.findall(r"\w{3,}", value.casefold())
                          if token not in _MISTAKE_STOPWORDS)
    return tokens


def _related_recommendations(course, question):
    """Saved-course materials related to one missed question (no AI call)."""
    candidates = []
    analysis = course.analysis if isinstance(course.analysis, dict) else {}

    def add(kind, title, detail, quote):
        if isinstance(title, str) and title.strip() and isinstance(detail, str) and detail.strip():
            candidates.append({
                "kind": kind, "title": title.strip(), "detail": detail.strip(),
                "source_quote": quote if isinstance(quote, str) else "",
            })

    for item in analysis.get("concepts", []) or []:
        if isinstance(item, dict):
            add("concept", item.get("title"), item.get("detail"), item.get("source_quote"))
    for item in analysis.get("key_definitions", []) or []:
        if isinstance(item, dict):
            add("definition", item.get("term"), item.get("definition"), item.get("source_quote"))
    for item in analysis.get("revision_notes", []) or []:
        if isinstance(item, dict):
            add("note", item.get("title"), item.get("detail"), item.get("source_quote"))
    question_tokens = _mistake_tokens(
        question.get("question"), question.get("explanation"),
        " ".join(question.get("options", []) if isinstance(question.get("options"), list) else []),
    )
    scored = []
    for order, item in enumerate(candidates):
        score = 3 * len(question_tokens & _mistake_tokens(item["title"]))
        score += len(question_tokens & _mistake_tokens(item["detail"]))
        if score:
            scored.append((-score, order, item))
    scored.sort(key=lambda entry: (entry[0], entry[1]))
    recommendations, seen = [], set()
    for _, _, item in scored:
        key = (item["title"].casefold(), item["source_quote"])
        if key not in seen:
            seen.add(key)
            recommendations.append(item)
        if len(recommendations) >= 3:
            break
    if not recommendations and question.get("source_quote"):
        recommendations.append({
            "kind": "source_review", "title": "",
            "detail": question.get("explanation", "") if isinstance(question.get("explanation"), str) else "",
            "source_quote": question.get("source_quote", ""),
        })
    return recommendations


# A linked corrective attempt marks its original mistake as corrected
# only at or above this share of correct answers (3/4 for the standard
# 4-question practice). Below it the mistake stays "in progress".
CORRECTIVE_CORRECTED_RATIO = 0.75


def _resolve_corrective_link(user, course, data):
    """Validate an optional corrective-practice link to an original mistake.

    Returns None for legacy text-only requests (unlinked practice stays
    supported). Raises ValueError (→ invalid_input) when a link is
    supplied but does not point at an owned, incorrect answer of this
    course, so a bad link never spends a provider call.
    """
    attempt_raw = data.get("attempt_id")
    question_index = data.get("question_index")
    case_raw = data.get("mistake_case_id")
    if attempt_raw is None and question_index is None and case_raw is None:
        return None
    if attempt_raw is None or question_index is None:
        raise ValueError("Corrective practice needs both the original attempt and the question it practices.")
    if isinstance(question_index, bool) or not isinstance(question_index, int):
        raise ValueError("Corrective practice must target one incorrect answer from the original attempt.")
    try:
        attempt = (
            QuizAttempt.objects.filter(
                id=uuid.UUID(str(attempt_raw)), user=user, quiz__course=course)
            .select_related("quiz").first()
        )
    except (ValueError, TypeError, AttributeError):
        attempt = None
    if attempt is None:
        raise ValueError("The original attempt for this corrective practice was not found in this course.")
    questions = attempt.quiz.questions or []
    answers = attempt.answers or []
    if not (0 <= question_index < len(questions) and question_index < len(answers)) \
            or not isinstance(questions[question_index], dict) \
            or answers[question_index] == questions[question_index].get("correct_index"):
        raise ValueError("Corrective practice must target an incorrect answer from that attempt.")
    case = None
    cases = MistakeCase.objects.filter(
        user=user, originating_attempt=attempt, question_index=question_index)
    if case_raw is not None:
        try:
            case = cases.filter(id=uuid.UUID(str(case_raw))).first()
        except (ValueError, TypeError, AttributeError):
            case = None
        if case is None:
            raise ValueError("The diagnosed mistake for this corrective practice was not found.")
    else:
        case = cases.order_by("-created_at").first()
    return {"attempt": attempt, "question_index": question_index, "case": case}


def _corrective_progress(attempt):
    """Per-question corrective status for one ORIGINAL attempt.

    Maps question_index → {"status", "corrective_attempts",
    "best_correct", "best_total"} from attempts of quizzes linked to
    this attempt. Pure read path: no provider calls. A mistake is
    "corrected" once ANY linked corrective attempt reaches the ratio
    threshold; a later weaker attempt never un-corrects it.
    """
    progress = {}
    linked_quizzes = Quiz.objects.filter(
        corrective_origin_attempt=attempt).exclude(corrective_question_index__isnull=True)
    if not linked_quizzes.exists():
        return progress
    for linked_attempt in QuizAttempt.objects.filter(
            user=attempt.user, quiz__in=linked_quizzes).select_related("quiz"):
        index = linked_attempt.quiz.corrective_question_index
        entry = progress.setdefault(index, {
            "status": "in_progress", "corrective_attempts": 0,
            "best_correct": 0, "best_total": 0, "_best_ratio": -1.0,
        })
        total = linked_attempt.total or 0
        correct = linked_attempt.correct or 0
        ratio = (correct / total) if total else 0.0
        entry["corrective_attempts"] += 1
        if ratio > entry["_best_ratio"]:
            entry["_best_ratio"] = ratio
            entry["best_correct"] = correct
            entry["best_total"] = total
        if ratio >= CORRECTIVE_CORRECTED_RATIO:
            entry["status"] = "corrected"
    for entry in progress.values():
        entry.pop("_best_ratio", None)
    return progress


def _serialize_mistake_case(case):
    quotes = [str(q) for q in (case.supporting_quotes or []) if isinstance(q, str) and q.strip()]
    misconceptions = []
    if case.hypothesis:
        misconceptions.append({
            "title": "", "detail": case.hypothesis,
            "source_quote": quotes[0] if quotes else "",
        })
    return {
        "id": str(case.id), "hypothesis": case.hypothesis, "confidence": case.confidence,
        "supporting_quotes": quotes, "source_quotes": quotes,
        "resolved": bool(case.resolved),
        "verified_attempt_id": str(case.verified_attempt_id) if case.verified_attempt_id else None,
        "resolution": case.resolution, "created_at": case.created_at.isoformat() if case.created_at else None,
        "misconceptions": misconceptions,
    }


def _attempt_payload(attempt, quiz_index=None):
    questions = attempt.quiz.questions or []
    answers = attempt.answers or []
    wrong_count = sum(
        1 for index, question in enumerate(questions)
        if index < len(answers) and isinstance(question, dict)
        and answers[index] != question.get("correct_index")
    )
    is_corrective = attempt.quiz.corrective_origin_attempt_id is not None
    return {
        "id": str(attempt.id), "quiz_id": str(attempt.quiz_id),
        "course_id": str(attempt.quiz.course_id), "course_title": attempt.quiz.course.title,
        "correct": attempt.correct, "total": attempt.total, "wrong_count": wrong_count,
        "is_corrective": is_corrective,
        # Quizzes have no stored title; the detective derives a stable
        # chronological "Quiz N" title per course plus its type/date so
        # original and corrective attempts are distinguishable at a glance.
        "quiz_type": "corrective" if is_corrective else "original",
        "quiz_title": f"Quiz {quiz_index}" if quiz_index else None,
        "quiz_created_at": attempt.quiz.created_at.isoformat() if attempt.quiz.created_at else None,
        "corrective_for": {
            "attempt_id": str(attempt.quiz.corrective_origin_attempt_id),
            "question_index": attempt.quiz.corrective_question_index,
        } if is_corrective else None,
        "completed_at": attempt.completed_at.isoformat() if attempt.completed_at else None,
    }


@require_GET
@authenticated
def mistake_detective(request):
    """Saved attempts and wrong answers for the Mistake Detective workspace.

    This read path never calls an AI provider: explanations and source quotes
    come from the stored quiz, diagnoses from stored MistakeCase rows, and
    recommendations from the already analyzed course.
    """
    attempts = list(
        QuizAttempt.objects.filter(user=request.user, quiz__course__owner=request.user)
        .select_related("quiz__course").order_by("-completed_at", "-id")
    )
    quiz_index_by_id = {}
    for course_id in {attempt.quiz.course_id for attempt in attempts}:
        for position, quiz in enumerate(
                Quiz.objects.filter(course_id=course_id).order_by("created_at", "id"), start=1):
            quiz_index_by_id[quiz.id] = position
    attempt_payloads = [
        _attempt_payload(attempt, quiz_index_by_id.get(attempt.quiz_id))
        for attempt in attempts
    ]
    courses, courses_by_id = [], {}
    for payload in attempt_payloads:
        entry = courses_by_id.get(payload["course_id"])
        if entry is None:
            entry = {
                "id": payload["course_id"], "title": payload["course_title"],
                "attempt_count": 0, "wrong_count": 0, "latest_attempt_id": payload["id"],
            }
            courses_by_id[payload["course_id"]] = entry
            courses.append(entry)
        entry["attempt_count"] += 1
        # Course mistake totals count ORIGINAL attempts only: errors made
        # while practicing a correction must not inflate (or replace)
        # the original mistake totals.
        if not payload["is_corrective"]:
            entry["wrong_count"] += payload["wrong_count"]

    def parse_uuid(name):
        raw = request.GET.get(name)
        if not raw:
            return None, None
        try:
            return uuid.UUID(raw), None
        except (ValueError, TypeError, AttributeError):
            return None, _error("not_found", "The requested attempt was not found.", 404)

    attempt_id, error = parse_uuid("attempt_id")
    if error is not None:
        return error
    course_id, error = parse_uuid("course_id")
    if error is not None:
        return error

    selected = None
    if attempt_id is not None:
        selected = next((a for a in attempts if a.id == attempt_id), None)
        if selected is None:
            return _error("not_found", "The requested attempt was not found.", 404)
    else:
        candidates = [a for a in attempts if course_id is None or a.quiz.course_id == course_id]
        # Default to the latest ORIGINAL (non-corrective) attempt with
        # mistakes: completing corrective practice must never replace
        # the original mistakes in this view. Corrective attempts stay
        # explicitly selectable via attempt_id.
        originals = [a for a in candidates if a.quiz.corrective_origin_attempt_id is None]
        selected = next((a for a in originals if _attempt_payload(a)["wrong_count"]), None)
        if selected is None and originals:
            selected = originals[0]
        if selected is None:
            selected = next((a for a in candidates if _attempt_payload(a)["wrong_count"]), None)
        if selected is None and candidates:
            selected = candidates[0]

    wrong_items = []
    if selected is not None:
        cases = {
            case.question_index: case
            for case in MistakeCase.objects.filter(
                user=request.user, originating_attempt=selected,
            ).order_by("created_at")
            if case.question_index is not None
        }
        answers = selected.answers or []
        progress = _corrective_progress(selected)
        for index, question in enumerate(selected.quiz.questions or []):
            if index >= len(answers) or not isinstance(question, dict):
                continue
            selected_index = answers[index]
            correct_index = question.get("correct_index")
            if selected_index == correct_index:
                continue
            options = question.get("options") if isinstance(question.get("options"), list) else []
            case = cases.get(index)
            corrective = progress.get(index)
            if case is not None and case.resolved:
                status = "corrected"
            elif corrective is not None:
                status = corrective["status"]
            else:
                status = "unresolved"
            wrong_items.append({
                "question_index": index,
                "question": question.get("question", ""),
                "options": options,
                "selected_index": selected_index,
                "selected_text": options[selected_index] if isinstance(selected_index, int) and 0 <= selected_index < len(options) else "",
                "correct_index": correct_index,
                "correct_text": options[correct_index] if isinstance(correct_index, int) and 0 <= correct_index < len(options) else "",
                "explanation": question.get("explanation", ""),
                "source_quote": question.get("source_quote", ""),
                "recommendations": _related_recommendations(selected.quiz.course, question),
                "diagnosis": _serialize_mistake_case(case) if case else None,
                "status": status,
                "corrective": ({
                    "attempts": corrective["corrective_attempts"],
                    "best_correct": corrective["best_correct"],
                    "best_total": corrective["best_total"],
                } if corrective is not None else None),
            })
    selected_payload = (
        _attempt_payload(selected, quiz_index_by_id.get(selected.quiz_id))
        if selected is not None else None)
    return JsonResponse({
        "courses": courses,
        "attempts": attempt_payloads,
        "selected_attempt": selected_payload,
        "wrong_items": wrong_items,
        "wrong_count": len(wrong_items),
        "corrected_count": sum(1 for item in wrong_items if item["status"] == "corrected"),
        "in_progress_count": sum(1 for item in wrong_items if item["status"] == "in_progress"),
        "remaining_count": sum(1 for item in wrong_items if item["status"] != "corrected"),
        "diagnosed_count": sum(1 for item in wrong_items if item["diagnosis"]),
    })


def _attempt_mistake_payload(result, attempt, question_index, case, cached):
    questions = attempt.quiz.questions or []
    question = questions[question_index] if 0 <= question_index < len(questions) else {}
    diagnosis = _serialize_mistake_case(case)
    payload = dict(result or {})
    payload.update({
        "course_id": str(attempt.quiz.course_id),
        "attempt_id": str(attempt.id),
        "question_index": question_index,
        "selected_index": (attempt.answers or [])[question_index],
        "correct_index": question.get("correct_index"),
        "correct_option": question.get("correct_index"),
        "mistake_case_id": str(case.id),
        "hypothesis": case.hypothesis,
        "supporting_quotes": diagnosis["supporting_quotes"],
        "misconception_count": len(diagnosis["misconceptions"]),
        "misconceptions": diagnosis["misconceptions"] if cached else payload.get("misconceptions", []),
        "cached": cached,
        "provisional": True,
    })
    if cached:
        payload["mistake"] = [{
            "question": question.get("question", ""),
            "selected_option": payload["selected_index"],
            "is_correct": False,
            "explanation": question.get("explanation", ""),
        }]
    return payload


@require_POST
@authenticated
def mistake_diagnosis(request):
    if request.content_type != "application/json":
        return _error("invalid_input", "Send a JSON body.", 400)
    try:
        data = json.loads(request.body) if request.body else {}
    except (ValueError, TypeError, UnicodeDecodeError):
        return _error("invalid_input", "Send a JSON body.", 400)
    if not isinstance(data, dict):
        return _error("invalid_input", "Send a JSON body.", 400)
    if data.get("attempt_id") is None and data.get("question_index") is None:
        return _execute(request, "mistake_diagnosis")

    try:
        attempt_id = uuid.UUID(str(data.get("attempt_id", "")))
    except (ValueError, TypeError, AttributeError):
        return _error("not_found", "The requested attempt was not found.", 404)
    question_index = data.get("question_index")
    if isinstance(question_index, bool) or not isinstance(question_index, int):
        return _error("invalid_input", "Select a question from a completed attempt.", 400)
    attempt = (
        QuizAttempt.objects.filter(user=request.user, quiz__course__owner=request.user)
        .select_related("quiz__course").filter(id=attempt_id).first()
    )
    if attempt is None:
        return _error("not_found", "The requested attempt was not found.", 404)
    questions = attempt.quiz.questions or []
    answers = attempt.answers or []
    if not (0 <= question_index < len(questions) and question_index < len(answers)):
        return _error("invalid_input", "Select a question from a completed attempt.", 400)
    question = questions[question_index]
    if not isinstance(question, dict) or answers[question_index] == question.get("correct_index"):
        return _error("invalid_input", "Diagnoses are available for incorrect answers.", 400)

    existing = (
        MistakeCase.objects.filter(user=request.user, originating_attempt=attempt, question_index=question_index)
        .order_by("-created_at").first()
    )
    if existing is not None:
        return JsonResponse(_attempt_mistake_payload({}, attempt, question_index, existing, cached=True))

    course = attempt.quiz.course
    if course.analysis_state != "ready":
        return _error("course_not_ready", "This course is still being analyzed. Check its progress.", 409)
    options = question.get("options") if isinstance(question.get("options"), list) else []
    selected_index = answers[question_index]
    correct_index = question.get("correct_index")
    details = (
        f"Question: {question.get('question', '')}\n"
        + "\n".join(
            f"{chr(65 + i) if i < 26 else i + 1}. {option}"
            for i, option in enumerate(options)
        )
        + f"\nSelected: {options[selected_index] if isinstance(selected_index, int) and 0 <= selected_index < len(options) else ''}"
        + f"\nCorrect: {options[correct_index] if isinstance(correct_index, int) and 0 <= correct_index < len(options) else ''}"
    )
    language = data.get("language", profile_for(request.user).language)
    if language != "auto" and language not in LANGUAGES:
        language = profile_for(request.user).language
    if language == "auto":
        language = detect_course_language(course.content, profile_for(request.user).language)
    try:
        result = run_task(
            "mistake_diagnosis", course_context(course, "mistake_diagnosis", details), language,
            details=details, service=get_service("mistake_diagnosis", priority=0),
        )
    except GroqError as exc:
        response = JsonResponse({"error": {
            "code": exc.code, "message": str(exc),
            **({"retry_after": exc.retry_after} if exc.retry_after is not None else {}),
            **({"kind": exc.rate_limit_kind} if getattr(exc, "rate_limit_kind", None) else {}),
        }}, status=exc.status)
        if exc.retry_after is not None:
            response["Retry-After"] = str(exc.retry_after)
        return response

    misconceptions = [m for m in (result.get("misconceptions") or []) if isinstance(m, dict)]
    mistake_data = (result.get("mistake") or [{}])[0] if isinstance(result.get("mistake"), list) else {}
    hypothesis = ""
    if misconceptions and isinstance(misconceptions[0].get("detail"), str):
        hypothesis = misconceptions[0]["detail"]
    elif isinstance(mistake_data, dict) and isinstance(mistake_data.get("explanation"), str):
        hypothesis = mistake_data["explanation"]
    quotes = []
    for item in misconceptions:
        quote = item.get("source_quote")
        if isinstance(quote, str) and quote.strip() and quote not in quotes:
            quotes.append(quote)
    if not quotes and isinstance(question.get("source_quote"), str) and question["source_quote"].strip():
        quotes.append(question["source_quote"])
    concept = None
    for recommendation in _related_recommendations(course, question):
        concept = CourseConcept.objects.filter(course=course, title__iexact=recommendation["title"]).first()
        if concept is not None:
            break
    case = MistakeCase.objects.create(
        user=request.user, concept=concept, originating_attempt=attempt,
        question_index=question_index, hypothesis=hypothesis[:500], confidence="low",
        supporting_quotes=quotes[:5], resolution="Provisional hypothesis only. Verify with a server-graded corrective question.",
    )
    MistakeObservation.objects.create(
        case=case, attempt=attempt, question_index=question_index,
        selected_option=selected_index if isinstance(selected_index, int) else None, is_correct=False,
    )
    return JsonResponse(_attempt_mistake_payload(result, attempt, question_index, case, cached=False))


@require_POST
@authenticated
def exam_rescue(request):
    if request.content_type == "application/json":
        return _execute(request, "exam_rescue")
    return _error("invalid_input", "Send a JSON body.", 400)


def _teachback_evaluation(raw):
    """Decode stored evaluation text (JSON going forward, legacy repr before)."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except (TypeError, ValueError):
            pass
        try:
            import ast

            parsed = ast.literal_eval(raw)
            return parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError, SyntaxError):
            return {}
    return {}


def _teachback_history(session, client_history=None):
    """Conversation history for the next Teach Back turn, rebuilt from the
    persisted session turns (student explanations + AI answers with the
    feedback/follow-up given that turn) so corrections and earlier
    explanations are remembered across submissions, navigation and
    refresh. Falls back to the client-supplied history for new sessions.
    """
    if session is None:
        return client_history
    turns = list(session.turn_records.order_by("turn_number", "created_at"))
    if not turns:
        return client_history
    evaluation = _teachback_evaluation(getattr(session, "evaluation", ""))
    messages = []
    for index, turn in enumerate(turns):
        content = (turn.content or "")[:800]
        if turn.role == "ai":
            feedback = getattr(turn, "feedback", "") or ""
            follow_up = getattr(turn, "follow_up_question", "") or ""
            if not feedback and index == len(turns) - 1:
                feedback = evaluation.get("feedback", "")
                follow_up = follow_up or evaluation.get("follow_up_question", "")
            if feedback:
                content += f"\n[Your previous feedback: {feedback[:400]}]"
            if follow_up:
                content += f"\n[Your previous follow-up question: {follow_up[:200]}]"
        messages.append({
            "role": "user" if turn.role == "student" else "assistant",
            "content": content,
        })
    return messages[-12:]


def _resolve_teachback_session(user, session_id):
    if not session_id:
        return None
    try:
        return TeachBackSession.objects.filter(
            id=uuid.UUID(str(session_id)), user=user).first()
    except (ValueError, TypeError, AttributeError):
        return None


@require_GET
@authenticated
def teach_back_latest(request):
    """Latest Teach Back session for a course, so returning to the tutor
    panel restores the last evaluation even after navigation or refresh."""
    try:
        course = owned_course(request.user, uuid.UUID(request.GET.get("course_id", "")))
    except (ValueError, TypeError, AttributeError):
        course = None
    if course is None:
        return _error("invalid_input", "Provide a valid course_id from course analysis.", 400)
    session = TeachBackSession.objects.filter(user=request.user, course=course).order_by("-created_at").first()
    if session is None:
        return JsonResponse({"session_id": None, "turns": [], "evaluation": {}, "turn_count": 0})
    return JsonResponse({
        "session_id": str(session.id), "turn_count": session.turn_count,
        "evaluation": _teachback_evaluation(session.evaluation),
        "turns": [
            {"turn_number": t.turn_number, "role": t.role, "content": t.content}
            for t in session.turn_records.order_by("turn_number", "created_at")
        ],
    })


@require_POST
@authenticated
def teach_back(request):
    if request.content_type == "application/json":
        return _execute(request, "teach_back")
    return _error("invalid_input", "Send a JSON body.", 400)


@require_POST
@authenticated
def offline_study_pack(request):
    if request.content_type == "application/json":
        return _execute(request, "offline_study_pack")
    return _error("invalid_input", "Send a JSON body.", 400)


@require_POST
@authenticated
def offline_sync(request):
    """Idempotent sync of offline quiz attempts. Server grades and records evidence."""
    if request.content_type != "application/json":
        return _error("invalid_input", "Send a JSON body.", 400)
    try:
        data = json.loads(request.body.decode("utf-8"))
    except Exception:
        return _error("invalid_input", "Invalid JSON body.", 400)
    items = data.get("attempts", [])
    if not isinstance(items, list) or len(items) > 100:
        return _error("invalid_input", "Provide attempts as a list (max 100).", 400)
    results = []
    for item in items:
        if not isinstance(item, dict):
            results.append({"status": "invalid", "message": "Invalid item."})
            continue
        pack_id = item.get("pack_id")
        client_attempt_id = item.get("client_attempt_id")
        quiz_id = item.get("quiz_id")
        answers = item.get("answers")
        payload_hash = item.get("payload_hash", "")
        pack = OfflinePack.objects.filter(id=pack_id, owner=request.user).first()
        if pack is None:
            results.append({"client_attempt_id": client_attempt_id, "status": "not_found", "message": "Pack not found."})
            continue
        if pack.revoked:
            results.append({"client_attempt_id": client_attempt_id, "status": "conflict", "message": "Pack revoked."})
            continue
        if pack.expires_at and pack.expires_at < timezone.now():
            results.append({"client_attempt_id": client_attempt_id, "status": "expired", "message": "Pack expired."})
            continue
        try:
            quiz = Quiz.objects.select_related("course").get(pk=uuid.UUID(str(quiz_id)), course__owner=request.user)
        except Exception:
            results.append({"client_attempt_id": client_attempt_id, "status": "not_found", "message": "Quiz not found."})
            continue
        if not isinstance(answers, list) or len(answers) != len(quiz.questions) or any(type(a) is not int or a not in range(4) for a in answers):
            results.append({"client_attempt_id": client_attempt_id, "status": "invalid", "message": "Invalid answers."})
            continue
        # compute server payload hash for integrity/conflict detection
        server_hash = hashlib.sha256(json.dumps({"quiz_id": str(quiz.id), "answers": answers}, separators=(",", ":"), sort_keys=True).encode()).hexdigest()
        if payload_hash and payload_hash != server_hash:
            results.append({"client_attempt_id": client_attempt_id, "status": "conflict", "message": "Payload hash mismatch."})
            continue
        receipt, receipt_created = OfflineAttemptReceipt.objects.get_or_create(
            pack=pack,
            client_attempt_id=client_attempt_id,
            defaults={
                "quiz": quiz,
                "quiz_version": str(quiz.created_at.isoformat()) if quiz.created_at else "",
                "answers": answers,
                "completed_at": timezone.now(),
                "payload_hash": server_hash,
                "sync_status": "pending",
            },
        )
        if not receipt_created:
            # idempotent: if same payload already synced/exists, report duplicate; if different payload, conflict
            if receipt.payload_hash != server_hash or str(receipt.quiz_id) != str(quiz.id):
                receipt.sync_status = "conflict"
                receipt.save(update_fields=["sync_status"])
                results.append({"client_attempt_id": client_attempt_id, "status": "conflict", "message": "Duplicate client_attempt_id with different payload."})
                continue
            results.append({"client_attempt_id": client_attempt_id, "status": "duplicate", "attempt_id": None, "message": "Already synced."})
            continue
        # server-side grading
        correct = sum(a == q["correct_index"] for a, q in zip(answers, quiz.questions))
        with transaction.atomic():
            attempt, created = QuizAttempt.objects.get_or_create(
                quiz=quiz, user=request.user,
                defaults={"answers": answers, "correct": correct, "total": len(answers)},
            )
            evidence = {"created_evidence": 0, "affected_concepts": 0}
            if created:
                award(request.user, f"quiz:{quiz.id}", 30 + round(correct / len(answers) * 20))
                from .learning import record_quiz_evidence
                evidence = record_quiz_evidence(user=request.user, quiz=quiz, attempt=attempt, answers=answers, questions=quiz.questions)
            receipt.sync_status = "synced" if created else "duplicate"
            receipt.synced_at = timezone.now()
            receipt.save(update_fields=["sync_status", "synced_at"])
        results.append({
            "client_attempt_id": client_attempt_id,
            "status": "synced" if created else "duplicate",
            "attempt_id": str(attempt.id),
            "correct": attempt.correct,
            "total": attempt.total,
            "already_submitted": not created,
            "evidence": evidence,
        })
    return JsonResponse({"results": results})


_LIGATURES = {
    "Ɵ": "ti", "ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl",
    "ﬅ": "st", "ﬆ": "st", "\u00ad": "",
}


def _clean_pdf_text(text):
    for src, dst in _LIGATURES.items():
        text = text.replace(src, dst)
    return text


def _extract_page_text(page):
    """Column-aware extraction for multi-column/slide layouts.

    Fragment coordinates are used to find a vertical gutter (a band with no
    text coverage) in the middle of the page; when one exists the page is
    read column by column, giving contiguous per-column text that models
    can quote verbatim. Single-column pages fall back to pypdf's default
    extraction, which is already reliable there.
    """
    fragments = []  # (x, y, font_size, text)

    def visitor(text, cm, tm, font_dict, font_size):
        if text and text.strip():
            fragments.append((float(tm[4]), float(tm[5]), float(font_size or 12), text))

    try:
        page.extract_text(visitor_text=visitor)
    except Exception:
        return page.extract_text() or ""
    if len(fragments) < 12:
        return page.extract_text() or ""
    try:
        width = float(page.mediabox.width) or 612.0
    except Exception:
        width = 612.0

    def est_width(frag):
        return len(frag[3]) * frag[2] * 0.52

    # Split at the least-covered vertical line in the middle band: column
    # gutters have near-zero text coverage even when a full-width title
    # fragment spans the page above the columns.
    candidates = sorted({f[0] for f in fragments} | {f[0] + est_width(f) for f in fragments})
    split_x = None
    for a, b in zip(candidates, candidates[1:]):
        mid = (a + b) / 2
        if not (0.28 * width <= mid <= 0.72 * width):
            continue
        coverage = sum(1 for f in fragments if f[0] <= mid < f[0] + est_width(f))
        left_n = sum(1 for f in fragments if f[0] < mid)
        right_n = len(fragments) - left_n
        if left_n < 0.2 * len(fragments) or right_n < 0.2 * len(fragments):
            continue
        if coverage <= 2:  # first (leftmost) real gutter between columns
            split_x = mid
            break
    if split_x is None:
        return page.extract_text() or ""

    def lines_of(frags):
        buckets = {}
        for x, y, size, text in frags:
            buckets.setdefault(round(y / 4), []).append((x, size, text))
        lines = []
        for key in sorted(buckets, reverse=True):  # PDF y grows upward
            parts = sorted(buckets[key])
            line = ""
            prev_x = prev_size = prev_text = None
            for x, size, text in parts:
                if prev_text is not None:
                    gap = x - (prev_x + len(prev_text) * prev_size * 0.52)
                    if not line.endswith(" ") and not text.startswith(" ") and gap > size * 0.55:
                        line += " "
                line += text
                prev_x, prev_size, prev_text = x, size, text
            if line.strip():
                lines.append(line.strip())
        return lines

    left = [f for f in fragments if f[0] < split_x]
    right = [f for f in fragments if f[0] >= split_x]

    def y_range(frags):
        ys = [f[1] for f in frags]
        return (min(ys), max(ys)) if ys else (0.0, 0.0)

    lo_l, hi_l = y_range(left)
    lo_r, hi_r = y_range(right)
    overlap = max(0.0, min(hi_l, hi_r) - max(lo_l, lo_r))
    shorter_span = min(hi_l - lo_l, hi_r - lo_r) or 1.0
    if overlap <= 0.35 * shorter_span:
        return page.extract_text() or ""
    return "\n".join(lines_of(left) + lines_of(right))


OCR_MIN_PAGE_CHARS = 40
_tess_langs_cache = None


def _tesseract_cmd():
    from django.conf import settings as dj_settings

    return getattr(dj_settings, "TESSERACT_CMD", "") or shutil.which("tesseract") or "/usr/bin/tesseract"


def _available_tess_langs():
    global _tess_langs_cache
    if _tess_langs_cache is not None:
        return _tess_langs_cache
    try:
        out = subprocess.run([_tesseract_cmd(), "--list-langs"], capture_output=True, text=True, timeout=20)
        langs = {ln.strip() for ln in out.stdout.splitlines()[1:] if ln.strip()}
    except Exception:
        langs = set()
    _tess_langs_cache = langs
    return langs


def _ocr_languages(requested):
    mapping = {"fr": ["fra"], "en": ["eng"], "ar": ["ara"], "auto": ["fra", "eng", "ara"]}
    wanted = mapping.get(requested if requested in mapping else "auto", ["fra", "eng", "ara"])
    available = _available_tess_langs()
    if not available:
        return None  # no working Tesseract binary/data: skip OCR entirely
    chosen = [ln for ln in wanted if ln in available]
    return "+".join(chosen) if chosen else None


def _ocr_page_text(pdf_path, page_no, langs, dpi=250):
    """OCR one rendered page with the local Tesseract binary (free, offline)."""
    pdftoppm = shutil.which("pdftoppm") or "/usr/bin/pdftoppm"
    with tempfile.TemporaryDirectory() as tmp:
        prefix = os.path.join(tmp, "page")
        try:
            subprocess.run(
                [pdftoppm, "-singlefile", "-png", "-gray", "-r", str(dpi),
                 "-f", str(page_no), "-l", str(page_no), pdf_path, prefix],
                check=True, capture_output=True, timeout=120,
            )
            image_path = prefix + ".png"
            if not os.path.exists(image_path):
                return ""
            if langs:
                try:
                    out = subprocess.run(
                        [_tesseract_cmd(), image_path, "stdout", "-l", langs, "--psm", "3"],
                        capture_output=True, text=True, timeout=180,
                    )
                    if out.returncode == 0 and out.stdout:
                        return out.stdout
                except Exception:
                    pass
            # Fallback: RapidOCR (pure-pip engine) when Tesseract is absent.
            from .document_extraction import _ocr_with_rapidocr

            return _ocr_with_rapidocr(image_path) or ""
        except Exception:
            return ""


def _ocr_worker_count(ocr_langs):
    """OCR concurrency budget. Tesseract runs as separate subprocesses
    (bounded by OCR_MAX_WORKERS, default 2). RapidOCR (the no-Tesseract
    fallback) peaks at >425 MB RSS per engine instance, so it is ALWAYS
    serialized to 1 — 4 concurrent in-process engines OOM-killed the
    shared 512 MiB Render container (2026-12-14 incident)."""
    if not ocr_langs:
        return 1
    try:
        count = int(os.getenv("OCR_MAX_WORKERS", "2"))
    except ValueError:
        count = 2
    return max(1, min(count, 4))


def _extract_pdf_sections(reader, pdf_path, ocr_langs, on_progress=None, allow_rapidocr=False,
                          completed=None, on_page=None):
    """Extract per-page text in order. Pages whose digital text layer is
    missing/too thin are OCR'd (only those pages); pages that remain
    unreadable get an explicit marker instead of being silently dropped.
    Returns (sections, unreadable_page_numbers, ocr_page_numbers).
    ``on_progress(done, total)`` fires as each page finishes.
    ``completed`` ({page_index: text}) resumes a previous interrupted
    extraction without redoing finished pages; ``on_page(index, text)``
    fires as each page's final text is known so the caller can checkpoint
    it (post-OCR or digital text, before unreadable-marker substitution).
    """
    sections = []
    unreadable = []
    ocr_pages = []
    needs_ocr = []
    completed = completed or {}
    # OCR runs when Tesseract langs exist. The RapidOCR fallback is opt-in
    # (worker only): the analyze() probe passes ocr_langs=None/default and
    # must stay a fast digital-only pass (see test_no_ocr_languages_*).
    use_ocr = bool(ocr_langs) or (allow_rapidocr and ocr_available())
    total_pages = len(reader.pages)
    done_pages = 0
    for index, page in enumerate(reader.pages):
        if index in completed:
            section = completed[index]
            sections.append(section)
            done_pages += 1
            if on_progress:
                on_progress(done_pages, total_pages)
            continue
        section = _clean_pdf_text(_extract_page_text(page))
        sections.append(section)
        if len(section.strip()) < OCR_MIN_PAGE_CHARS and use_ocr:
            needs_ocr.append(index)
        else:
            done_pages += 1
            if on_progress:
                on_progress(done_pages, total_pages)
            if on_page:
                on_page(index, section)
    if needs_ocr:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        def _ocr(index):
            return index, _clean_pdf_text(_ocr_page_text(pdf_path, index + 1, ocr_langs))

        with ThreadPoolExecutor(max_workers=_ocr_worker_count(ocr_langs)) as executor:
            futures = [executor.submit(_ocr, index) for index in needs_ocr]
            for future in as_completed(futures):
                index, ocr_text = future.result()
                done_pages += 1
                if on_progress:
                    on_progress(done_pages, total_pages)
                if len(ocr_text.strip()) >= OCR_MIN_PAGE_CHARS:
                    sections[index] = ocr_text
                    ocr_pages.append(index + 1)
                if on_page:
                    # Checkpoint the final per-page text (OCR result when
                    # usable, otherwise the thin digital text) so a restart
                    # never re-OCRs this page.
                    on_page(index, sections[index])
    for index, section in enumerate(sections):
        if index in ocr_pages:
            continue
        if not section.strip():
            unreadable.append(index + 1)
            sections[index] = f"[Page {index + 1} contains an image that could not be read.]"
    ocr_pages.sort()
    return sections, unreadable, ocr_pages


def _page_has_images(page):
    try:
        return len(list(page.images)) > 0
    except Exception:
        return False


def _pdf_classification(sections, has_images):
    """Decide digital vs background-OCR handling from probe results.

    Regression guard (c2 - NoSQL.pdf): a slide deck whose title/diagram
    pages have <40 readable chars must NOT be classified as a scanned
    document and rejected — classification uses overall text coverage:
    scanned-like means almost no readable text overall, or most pages
    thin/empty. A few empty image pages in an otherwise rich document go
    to the background OCR path, but only when an OCR engine exists;
    otherwise the digital path keeps them as visible markers.
    Returns (needs_background, scanned_like).
    """
    total = len(sections)
    if total == 0:
        return True, True
    # Empty pages were replaced by "[Page N ...]" markers during probing;
    # measure those as zero-length or the marker text itself (~53 chars)
    # would disguise a scanned page as a thin-but-readable one.
    lengths = [0 if (s or "").strip().startswith("[Page ") else len((s or "").strip())
               for s in sections]
    readable = sum(lengths)
    empty_image = sum(1 for ln, img in zip(lengths, has_images) if ln == 0 and img)
    thin_or_empty = sum(1 for ln, img in zip(lengths, has_images)
                        if ln < OCR_MIN_PAGE_CHARS and img)
    # Scanned-like is a proportion, not an absolute char count: a tiny
    # legitimate one-page document must stay on the digital path.
    scanned_like = (thin_or_empty / total) > 0.5
    # Thin pages carrying images (slide titles over screenshots/diagrams)
    # also go to the background path so the worker can OCR their visual
    # content instead of silently ignoring it. When no OCR engine is
    # available, analyze() downgrades non-scanned documents back to the
    # digital path (text layer kept, markers visible) rather than failing.
    thin_image = sum(1 for ln, img in zip(lengths, has_images)
                     if 0 < ln < OCR_MIN_PAGE_CHARS and img)
    return bool(scanned_like or empty_image > 0 or thin_image > 0), bool(scanned_like)


def _store_image_course_background(request, uploaded, data, title_stem):
    """Image uploads are OCR'd by the worker (can be slow); store queued."""
    if not ocr_available():
        return _document_error_response(DocumentError(
            "ocr_unavailable",
            "No OCR engine is available on the server to read this image.",
            supported_details()))
    from .source_storage import store_source

    file_hash = hashlib.sha256(data).hexdigest()
    existing = Course.objects.filter(owner=request.user, source_file_hash=file_hash).first()
    if existing:
        if existing.analysis_state != "ready":
            return JsonResponse(_course_progress(existing), status=202)
        return JsonResponse({**existing.analysis, "course_id": str(existing.id), "already_exists": True})
    ext = os.path.splitext(uploaded.name or "")[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"):
        ext = ".png"
    stored_path = store_source(data, ext)
    language = request.POST.get("language") or profile_for(request.user).language
    if language not in LANGUAGES:
        language = "en"
    course = Course.objects.create(
        owner=request.user,
        title=(request.POST.get("title") or title_stem)[:180],
        content="", content_hash=file_hash, language=language,
        analysis_state="queued", analysis_progress=0, analysis_total=1,
        analysis_chunk_chars=SECTION_CHARS,
        source_pdf_path=stored_path, source_file_hash=file_hash,
        source_format="image",
    )
    return JsonResponse(_course_progress(course), status=202)


def _pdf_text_simple(data):
    """Digital text-layer extraction for Drive PDFs / tutor attachments."""
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise DocumentError(
            "corrupted_document", "This PDF could not be read.", supported_details()) from exc
    if getattr(reader, "is_encrypted", False) is True:
        raise DocumentError(
            "protected_document", "This PDF is password-protected.", supported_details())
    if len(reader.pages) > 500:
        raise DocumentError(
            "document_too_large", "This PDF exceeds 500 pages.", supported_details())
    sections = [_clean_pdf_text(_extract_page_text(p)) for p in reader.pages]
    readable = [s for s in sections if s.strip()]
    if not readable:
        raise DocumentError(
            "unreadable_document",
            "This PDF has no readable text layer (it may be a scan). "
            "Upload it as a course so its pages can be OCR'd.",
            supported_details())
    return "\f".join(sections)


_GOOGLE_ID_RE = re.compile(r"/d/([A-Za-z0-9_-]{10,})")


def _google_file_id(value):
    text = str(value or "").strip()
    match = _GOOGLE_ID_RE.search(text)
    if match:
        return match.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{10,}", text):
        return text
    return None


_GOOGLE_EXPORTS = {
    "application/vnd.google-apps.document": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    "application/vnd.google-apps.presentation": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
}


def _google_export_downloader(file_id):
    """Download a Google Drive/Docs/Sheets/Slides file via a service account.

    Requires env GOOGLE_SERVICE_ACCOUNT_JSON pointing at a service-account
    key whose account has been shared on the file. Returns (bytes, name).
    """
    creds_path = (os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
                  or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") or "")
    if not creds_path or not os.path.exists(creds_path):
        raise DocumentError(
            "google_not_configured",
            "Google import is not configured on this server. "
            "Export the file (File > Download) and upload it instead.",
            supported_details())
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account

    creds = service_account.Credentials.from_service_account_file(
        creds_path, scopes=["https://www.googleapis.com/auth/drive.readonly"])
    session = AuthorizedSession(creds)
    base = "https://www.googleapis.com/drive/v3/files"
    try:
        meta = session.get(f"{base}/{file_id}",
                           params={"fields": "name,mimeType"}, timeout=30)
        if meta.status_code == 404:
            raise DocumentError(
                "google_import_failed",
                "This Google file was not found, or it is not shared with the "
                "import account. Check the link and sharing settings.",
                supported_details())
        meta.raise_for_status()
        info = meta.json()
        mime = info.get("mimeType") or ""
        name = info.get("name") or "google-file"
        export = _GOOGLE_EXPORTS.get(mime)
        if export:
            url = f"{base}/{file_id}/export"
            params = {"mimeType": export[0]}
            suffix = export[1]
        else:
            url = f"{base}/{file_id}"
            params = {"alt": "media"}
            suffix = ".pdf" if mime == "application/pdf" else ""
        resp = session.get(url, params=params, timeout=120)
        resp.raise_for_status()
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError(
            "google_import_failed",
            "Google import failed. Check the link and sharing settings, "
            "or export the file and upload it instead.",
            supported_details()) from exc
    if not os.path.splitext(name)[1] and suffix:
        name = name + suffix
    return resp.content, name


def _google_import_course(request, payload):
    file_id = _google_file_id(payload.get("drive_url"))
    if not file_id:
        return _error("invalid_input",
                      "Enter a valid Google Drive, Docs, Sheets or Slides link.", 400)
    try:
        data, filename = _google_export_downloader(file_id)
    except DocumentError as exc:
        return _document_error_response(exc)
    except Exception:
        logging.getLogger(__name__).exception("Google import failed")
        return _document_error_response(DocumentError(
            "google_import_failed",
            "Google import failed. Export the file and upload it instead.",
            supported_details()))
    if len(data) > MAX_FILE_BYTES:
        return _document_error_response(DocumentError(
            "file_too_large",
            f"This file exceeds the {MAX_FILE_BYTES // (1024 * 1024)} MB limit.",
            supported_details()))
    try:
        detected = detect_format(data, filename)
        if detected == "pdf":
            text, fmt = _pdf_text_simple(data), "pdf"
        elif detected == "image":
            text, fmt = extract_document(data, filename)["text"], "image"
        else:
            result = extract_document(data, filename)
            text, fmt = result["text"], result["format"]
    except DocumentError as exc:
        return _document_error_response(exc)
    stem = os.path.splitext(filename)[0] or "Google document"
    return _execute(
        request, "analysis", course_text=text,
        course_title=str(payload.get("title") or stem)[:180], source_format=fmt)


MAX_TUTOR_ATTACHMENTS = 20


@require_http_methods(["GET", "POST"])
@authenticated
def tutor_attachments(request):
    if request.method == "GET":
        items = [
            {"id": str(a.id), "title": a.title, "format": a.source_format,
             "chars": len(a.content or ""), "created_at": a.created_at.isoformat()}
            for a in TutorAttachment.objects.filter(user=request.user).order_by("-created_at")
        ]
        return JsonResponse({"items": items})
    uploaded = request.FILES.get("file")
    if not uploaded:
        return _document_error_response(DocumentError(
            "missing_file", "No file was received.", supported_details()))
    if uploaded.size > MAX_FILE_BYTES:
        return _document_error_response(DocumentError(
            "file_too_large",
            f"This file exceeds the {MAX_FILE_BYTES // (1024 * 1024)} MB limit.",
            supported_details()))
    if TutorAttachment.objects.filter(user=request.user).count() >= MAX_TUTOR_ATTACHMENTS:
        return _error("too_many_attachments",
                      f"You can attach at most {MAX_TUTOR_ATTACHMENTS} documents. "
                      "Remove one before attaching another.", 400)
    data = uploaded.read()
    try:
        detected = detect_format(data, uploaded.name)
        if detected == "pdf":
            text, fmt = _pdf_text_simple(data), "pdf"
        else:
            result = extract_document(data, uploaded.name)
            text, fmt = result["text"], result["format"]
    except DocumentError as exc:
        return _document_error_response(exc)
    stem = os.path.splitext(uploaded.name or "attachment")[0] or "Attachment"
    attachment = TutorAttachment.objects.create(
        user=request.user,
        title=(request.POST.get("title") or stem)[:180],
        content=text, source_format=fmt)
    return JsonResponse({
        "id": str(attachment.id), "title": attachment.title,
        "format": attachment.source_format, "chars": len(text),
    }, status=201)


@require_http_methods(["DELETE"])
@authenticated
def tutor_attachment_delete(request, attachment_id):
    deleted, _ = TutorAttachment.objects.filter(
        user=request.user, id=attachment_id).delete()
    if not deleted:
        return _error("not_found", "Attachment not found.", 404)
    return JsonResponse({"ok": True})


@require_POST
@authenticated
def analyze(request):
    if request.content_type == "application/json":
        try:
            payload = json.loads(request.body or b"{}")
        except (ValueError, TypeError):
            payload = {}
        if isinstance(payload, dict) and payload.get("drive_url"):
            return _google_import_course(request, payload)
        return _execute(request, "analysis")
    pdf = request.FILES.get("file")
    if not pdf:
        return _document_error_response(
            DocumentError("missing_file", "No file was received.", supported_details()))
    if pdf.size > MAX_FILE_BYTES:
        return _document_error_response(DocumentError(
            "file_too_large",
            f"This file exceeds the {MAX_FILE_BYTES // (1024 * 1024)} MB limit.",
            supported_details()))
    sync_text = None
    sync_format = "pdf"
    title_stem = "course"
    try:
        pdf.seek(0)
        data = pdf.read()
        try:
            detected = detect_format(data, pdf.name)
        except DocumentError as exc:
            return _document_error_response(exc)
        title_stem = os.path.splitext(pdf.name)[0]
        if detected == "image":
            return _store_image_course_background(request, pdf, data, title_stem)
        if detected != "pdf":
            try:
                extracted = extract_document(data, pdf.name)
            except DocumentError as exc:
                return _document_error_response(exc)
            return _execute(
                request, "analysis", course_text=extracted["text"],
                course_title=request.POST.get("title") or title_stem,
                source_format=detected)
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        try:
            reader = PdfReader(tmp_path)
            if getattr(reader, "is_encrypted", False) is True:
                return _document_error_response(DocumentError(
                    "protected_document",
                    "This PDF is password-protected and cannot be opened.",
                    supported_details()))
            page_count = len(reader.pages)
            if page_count > 500:
                return _document_error_response(DocumentError(
                    "document_too_large",
                    "This PDF exceeds 500 pages.", supported_details()))
            requested_lang = request.POST.get("language") or profile_for(request.user).language
            # Fast digital probe first: purely digital PDFs keep the instant
            # synchronous path; scanned/mixed PDFs go to the background
            # worker (extraction + analysis with real progress, resumable).
            digital, digital_unreadable, _ = _extract_pdf_sections(reader, tmp_path, None)
            has_images = [_page_has_images(pg) for pg in reader.pages]
            needs_background, scanned_like = _pdf_classification(digital, has_images)
            ocr_ready = bool(_ocr_languages(requested_lang)) or ocr_available()
            if needs_background and not ocr_ready and not scanned_like:
                # Rich text layer with a few image-only pages, but no OCR
                # engine: keep the readable document (empty pages stay as
                # visible markers) instead of rejecting the whole upload.
                needs_background = False
            if not needs_background:
                length = sum(len(s) + 1 for s in digital)
                if length > MAX_DOCUMENT_CHARS:
                    return _document_error_response(DocumentError(
                        "document_too_large",
                        "This document exceeds 1,000,000 extracted characters.",
                        supported_details()))
                text = "\f".join(digital)
                readable = [s for s in digital
                            if s.strip() and not s.strip().startswith("[Page ")]
                if not readable:
                    return _document_error_response(DocumentError(
                        "unreadable_document",
                        "No readable text could be found in this PDF. "
                        "If it is a scan, try a clearer scan or a text-based PDF.",
                        supported_details()))
                sync_text = text
                # Free the raw upload + per-page lists before the (potentially
                # minutes-long) synchronous analysis below: on the 512 MiB
                # Render container shared with the worker process, holding
                # every copy through the AI call is a needless peak.
                del data, digital, reader
                import gc as _gc
                _gc.collect()
            else:
                if not ocr_ready:
                    return _document_error_response(DocumentError(
                        "unreadable_document",
                        "This PDF looks like a scan and no OCR engine is available "
                        "on the server to read it.",
                        supported_details()))
                from .source_storage import store_source

                file_hash = hashlib.sha256(data).hexdigest()
                existing = Course.objects.filter(owner=request.user, source_file_hash=file_hash).first()
                if existing:
                    if existing.analysis_state != "ready":
                        return JsonResponse(_course_progress(existing), status=202)
                    return JsonResponse({**existing.analysis, "course_id": str(existing.id), "already_exists": True})
                stored_path = store_source(data, ".pdf")
                language = requested_lang
                if language == "auto" or language not in LANGUAGES:
                    language = detect_course_language("\n".join(digital), profile_for(request.user).language)
                course = Course.objects.create(
                    owner=request.user,
                    title=(request.POST.get("title") or title_stem)[:180],
                    content="",
                    content_hash=file_hash,
                    language=language,
                    analysis_state="queued",
                    analysis_progress=0,
                    analysis_total=page_count,
                    analysis_chunk_chars=SECTION_CHARS,
                    source_pdf_path=stored_path,
                    source_file_hash=file_hash,
                    source_format="pdf",
                )
                return JsonResponse(_course_progress(course), status=202)
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    except DocumentError as exc:
        return _document_error_response(exc)
    except Exception:
        logging.getLogger(__name__).exception("PDF extraction failed")
        return _document_error_response(DocumentError(
            "corrupted_document",
            "This PDF could not be read. It may be damaged or incomplete.",
            supported_details()))
    return _execute(
        request, "analysis", course_text=sync_text,
        course_title=request.POST.get("title") or title_stem,
        source_format=sync_format,
    )


@require_GET
@authenticated
def course_progress(request, course_id):
    course = owned_course(request.user, course_id)
    if course is None:
        return _error("not_found", "Course not found.", 404)
    return JsonResponse(_course_progress(course))


@require_POST
@authenticated
def reanalyze_course(request, course_id):
    """Re-run analysis with current prompts. The existing analysis is kept
    until a validated replacement succeeds (worker overwrites only on
    completion; the sync path below replaces only after validation), and
    queued work resumes from scratch with the new prompts."""
    course = owned_course(request.user, course_id)
    if course is None:
        return _error("not_found", "Course not found.", 404)
    if course.analysis_state in ("queued", "processing"):
        return _error("course_not_ready", "This course is already being prepared. Please wait for it to finish.", 409)
    if len(course.content) > MAX_COURSE_CHARS:
        course.analysis_state = "queued"
        course.analysis_parts = []
        course.analysis_progress = 0
        course.analysis_total = len(course_sections(course.content))
        course.analysis_chunk_chars = SECTION_CHARS
        course.analysis_retry_at = timezone.now()
        course.analysis_retry_count = 0
        course.analysis_error = ""
        course.analysis_error_code = ""
        course.save(update_fields=[
            "analysis_state", "analysis_parts", "analysis_progress", "analysis_total",
            "analysis_chunk_chars", "analysis_retry_at", "analysis_retry_count", "analysis_error",
        ])
        return JsonResponse(_course_progress(course), status=202)
    try:
        result = run_task(
            "analysis", course.content, course.language or profile_for(request.user).language,
            service=get_service("analysis"),
        )
    except GroqError as exc:
        response = JsonResponse({"error": {
            "code": exc.code, "message": str(exc),
            **({"retry_after": exc.retry_after} if exc.retry_after is not None else {}),
            **({"kind": exc.rate_limit_kind} if getattr(exc, "rate_limit_kind", None) else {}),
        }}, status=exc.status)
        if exc.retry_after is not None:
            response["Retry-After"] = str(exc.retry_after)
        return response
    except (ValueError, TypeError) as exc:
        return _error("invalid_input", str(exc), 400)
    course.analysis = result
    course.analysis_state = "ready"
    course.analysis_error = ""
    course.analysis_error_code = ""
    course.save(update_fields=["analysis", "analysis_state", "analysis_error", "analysis_error_code"])
    return JsonResponse({**result, "course_id": str(course.id)})


@require_POST
@authenticated
def retry_course(request, course_id):
    course = owned_course(request.user, course_id)
    if course is None:
        return _error("not_found", "Course not found.", 404)
    if course.analysis_state != "failed":
        return _error("invalid_state", "Only failed analyses can be retried.", 409)
    course.analysis_state = "queued"
    course.analysis_retry_at = timezone.now()
    course.analysis_retry_count = 0
    course.analysis_error = ""
    course.analysis_error_code = ""
    course.save(update_fields=["analysis_state", "analysis_retry_at", "analysis_retry_count", "analysis_error", "analysis_error_code"])
    return JsonResponse(_course_progress(course), status=202)


@require_POST
@authenticated
def quiz(request):
    return _execute(request, "quiz")


@require_POST
@authenticated
def corrective_practice(request):
    return _execute(request, "corrective_practice")


@require_GET
@authenticated
def quiz_job_status(request, job_id):
    job = (
        QuizGenerationJob.objects.filter(id=job_id)
        .filter(Q_owner_or_course_owner(request.user))
        .select_related("quiz")
        .first()
    )
    if job is None:
        return _error("not_found", "Quiz generation job not found.", 404)
    return JsonResponse(_job_payload(job))


@require_POST
@authenticated
def quiz_job_cancel(request, job_id):
    job = QuizGenerationJob.objects.filter(id=job_id).filter(Q_owner_or_course_owner(request.user)).first()
    if job is None:
        return _error("not_found", "Quiz generation job not found.", 404)
    if job.status in ("queued", "processing"):
        job.status = "cancelled"
        job.error = "Cancelled by student. Saved questions can be resumed."
        job.generated_count = len(job.questions or [])
        job.save(update_fields=["status", "error", "generated_count", "updated_at"])
    return JsonResponse(_job_payload(job))


@require_POST
@authenticated
def quiz_job_finalize(request, job_id):
    """Finalize a generation with the questions validated so far.

    Used when the student starts a manual quiz with the available
    questions, or when a Smart Quiz reaches its 60-second window: the
    saved questions become the quiz and remaining generation stops
    (the worker observes status=ready and exits without regenerating).
    Idempotent: finalizing an already-ready job returns the same quiz.
    """
    job = QuizGenerationJob.objects.filter(id=job_id).filter(Q_owner_or_course_owner(request.user)).first()
    if job is None:
        return _error("not_found", "Quiz generation job not found.", 404)
    if job.status == "ready" and job.quiz_id:
        return JsonResponse(_job_payload(job))
    saved = [q for q in (job.questions or []) if isinstance(q, dict) and q.get("question")]
    if not saved:
        return _error("no_questions_ready", "No validated questions are available yet.", 409)
    with transaction.atomic():
        locked = QuizGenerationJob.objects.select_for_update().get(pk=job.pk)
        if locked.quiz_id:
            return JsonResponse(_job_payload(locked))
        questions = [q for q in (locked.questions or []) if isinstance(q, dict) and q.get("question")]
        if not questions:
            return _error("no_questions_ready", "No validated questions are available yet.", 409)
        quiz = Quiz.objects.create(course=locked.course, questions=questions)
        locked.quiz = quiz
        locked.status = "ready"
        locked.generated_count = len(questions)
        locked.error = ""
        locked.save(update_fields=["quiz", "status", "generated_count", "error", "updated_at"])
        payload = _job_payload(locked)
    return JsonResponse(payload)


@require_POST
@authenticated
def quiz_job_resume(request, job_id):
    job = QuizGenerationJob.objects.filter(id=job_id).filter(Q_owner_or_course_owner(request.user)).first()
    if job is None:
        return _error("not_found", "Quiz generation job not found.", 404)
    if job.status in ("cancelled", "failed") and len(job.questions or []) < job.requested_count:
        job.status = "queued"
        job.retry_at = timezone.now()
        job.error = ""
        job.attempts = 0
        job.save(update_fields=["status", "retry_at", "error", "attempts", "updated_at"])
    return JsonResponse(_job_payload(job))


def Q_owner_or_course_owner(user):
    from django.db.models import Q

    return Q(owner=user) | Q(course__owner=user)


@require_POST
@authenticated
def explain(request):
    return _execute(request, "explanation")


@require_POST
@authenticated
def weaknesses(request):
    return _execute(request, "weaknesses")


@require_POST
@authenticated
def study_plan(request):
    return _execute(request, "study_plan")


def _web_results_for(details):
    """Fetch attributed web results only when the question needs them."""
    status = {"attempted": False, "available": False, "provider": "Yahoo Search"}
    if not needs_web_search(details):
        return [], status
    status["attempted"] = True
    try:
        results = search_web(details, limit=5)
    except Exception:
        return [], status
    status["available"] = bool(results)
    return [
        {"ref": f"W{index + 1}", "kind": "web", **result}
        for index, result in enumerate(results)
    ], status


def _persist_social_tutor_message(user, details, answer, course=None):
    """Persist a conversational (greeting/social) exchange: no sources,
    no basis badge, linked to the course when one was selected."""
    return TutorMessage.objects.create(
        course=course, user=user, question=details,
        answer=answer, source_quote="", sources=[], basis="")


def _social_tutor_result(user, details, course=None):
    """Localized social reply dict, or None when the message is not purely
    social. Persists the exchange exactly once when it fires."""
    reply = detect_social_reply(details)
    if not reply:
        return None
    _persist_social_tutor_message(user, details, reply, course)
    return {"answer": reply, "source_quote": "", "sources": [], "web_sources": [], "basis": ""}


def _persist_global_tutor_message(user, details, result):
    sources = [
        {**source, "kind": source.get("kind") or "course"} for source in (result.get("sources") or [])
    ] + [
        {**source, "kind": "web"} for source in (result.get("web_sources") or [])
    ]
    primary = None
    for source in result.get("sources") or []:
        primary = Course.objects.filter(owner=user, pk=source.get("course_id")).first()
        if primary is not None:
            break
    return TutorMessage.objects.create(
        course=primary, user=user, question=details,
        answer=result["answer"], source_quote=result.get("source_quote", ""),
        sources=sources, basis=result.get("basis", ""),
    )


def _tutor_done_payload(result, web_status=None):
    return {
        "answer": result["answer"],
        "source_quote": result.get("source_quote", ""),
        "sources": result.get("sources") or [],
        "web_sources": result.get("web_sources") or [],
        "basis": result.get("basis", ""),
        "web_search": web_status or {"attempted": False, "available": False, "provider": "Yahoo Search"},
    }


def _groq_error_response(exc):
    response = JsonResponse({"error": {
        "code": exc.code, "message": str(exc),
        **({"retry_after": exc.retry_after} if exc.retry_after is not None else {}),
            **({"kind": exc.rate_limit_kind} if getattr(exc, "rate_limit_kind", None) else {}),
        **({"kind": exc.rate_limit_kind} if getattr(exc, "rate_limit_kind", None) else {}),
    }}, status=exc.status)
    if exc.retry_after is not None:
        response["Retry-After"] = str(exc.retry_after)
    return response


def _global_tutor_json(request, data):
    """Non-streaming global tutor (fallback when SSE is unavailable)."""
    from .workflows import run_global_tutor

    details = data.get("details", "")
    if not isinstance(details, str) or not details.strip():
        return _error("invalid_input", "details are required for this task", 400)
    language = data.get("language", profile_for(request.user).language)
    if language != "auto" and language not in LANGUAGES:
        return _error("invalid_input", "language must be en, fr, ar, or auto", 400)
    course = None
    if data.get("course_id"):
        try:
            course = owned_course(request.user, uuid.UUID(str(data["course_id"])))
        except (ValueError, TypeError, AttributeError):
            course = None
        if course is None:
            return _error("invalid_input", "Provide a valid course_id from course analysis.", 400)
        if course.analysis_state != "ready":
            return _error("course_not_ready", "This course is still being analyzed. Check its progress.", 409)
    scope = data.get("scope") or ("course" if course is not None else "all")
    social = _social_tutor_result(request.user, details, course)
    if social is not None:
        return JsonResponse(_tutor_done_payload(
            social, {"attempted": False, "available": False, "provider": "Yahoo Search"}))
    if scope == "course" and course is not None and not is_course_relevant(
            details, data.get("history"), course.content or ""):
        # Unrelated to the selected course: search the whole library
        # (and general/web knowledge) instead of forcing this course.
        scope = "all"
    passages = retrieve_library_passages(
        request.user, details, current_course=course, history=data.get("history"),
        only_course=course if scope == "course" else None,
    )
    web_results, web_status = _web_results_for(details)
    try:
        result = run_global_tutor(
            passages, web_results, language, details=details,
            history=data.get("history"), service=get_service("tutor"),
        )
    except GroqError as exc:
        return _groq_error_response(exc)
    except (ValueError, TypeError) as exc:
        return _error("invalid_input", str(exc), 400)
    _persist_global_tutor_message(request.user, details, result)
    return JsonResponse(_tutor_done_payload(result, web_status))


@require_POST
@authenticated
def tutor(request):
    if request.content_type != "application/json":
        return _error("invalid_input", "Send a JSON body.", 400)
    try:
        data = json.loads(request.body) if request.body else {}
    except (ValueError, TypeError, UnicodeDecodeError):
        return _error("invalid_input", "Send a JSON body.", 400)
    if not isinstance(data, dict):
        return _error("invalid_input", "Send a JSON body.", 400)
    if data.get("scope") == "all" or not data.get("course_id"):
        return _global_tutor_json(request, data)
    # Course-scoped JSON path: social messages get a conversational reply
    # with no model call; course-unrelated questions fall back to global
    # retrieval instead of forcing this course's context.
    details = data.get("details", "")
    if isinstance(details, str) and details.strip():
        resolved = None
        try:
            resolved = owned_course(request.user, uuid.UUID(str(data["course_id"])))
        except (ValueError, TypeError, AttributeError):
            resolved = None
        if resolved is not None:
            social = _social_tutor_result(request.user, details, resolved)
            if social is not None:
                return JsonResponse(_tutor_done_payload(
                    social, {"attempted": False, "available": False, "provider": "Yahoo Search"}))
            if data.get("scope") != "all" and not is_course_relevant(
                    details, data.get("history"), resolved.content or ""):
                return _global_tutor_json(request, data)
    return _execute(request, "tutor")


@require_POST
@authenticated
def tutor_stream(request):
    """Streamed tutor/Teach Back: SSE answer deltas, then a validated done
    event carrying structured course/web sources (or an error event)."""
    from django.http import StreamingHttpResponse

    from .workflows import run_global_tutor_stream, run_teachback_stream

    if request.content_type != "application/json":
        return _error("invalid_input", "Send a JSON body.", 400)
    try:
        data = json.loads(request.body) if request.body else {}
        if not isinstance(data, dict):
            raise ValueError("The request must be an object")
    except (ValueError, TypeError, UnicodeDecodeError):
        return _error("invalid_input", "Send a JSON body.", 400)
    mode = data.get("mode", "tutor")
    if mode not in ("tutor", "teach_back"):
        return _error("invalid_input", "mode must be tutor or teach_back", 400)
    scope = data.get("scope") or ("course" if data.get("course_id") else "all")
    course = None
    if data.get("course_id"):
        try:
            course = owned_course(request.user, uuid.UUID(str(data["course_id"])))
        except (ValueError, TypeError, AttributeError):
            course = None
        if course is None:
            return _error("invalid_input", "Provide a valid course_id from course analysis.", 400)
        if course.analysis_state != "ready":
            return _error("course_not_ready", "This course is still being analyzed. Check its progress.", 409)
    elif mode == "teach_back" or scope == "course":
        return _error("invalid_input", "Provide a valid course_id from course analysis.", 400)
    details = data.get("details", "")
    if not isinstance(details, str) or not details.strip():
        return _error("invalid_input", "details are required for this task", 400)
    language = data.get("language", profile_for(request.user).language)
    if language != "auto" and language not in LANGUAGES:
        return _error("invalid_input", "language must be en, fr, ar, or auto", 400)
    history = data.get("history")
    teachback_session = (
        _resolve_teachback_session(request.user, data.get("session_id"))
        if mode == "teach_back" else None)
    if teachback_session is not None:
        # Continuity: the model sees earlier explanations, corrections and
        # follow-up questions from the persisted session — not just what
        # the client happened to resend.
        history = _teachback_history(teachback_session, history)
    if mode == "tutor":
        # Intent before retrieval: pure greetings/social messages get a
        # localized conversational reply with no model call, no course
        # retrieval and no citations.
        social = detect_social_reply(details)
        if social:
            def social_events():
                _persist_social_tutor_message(request.user, details, social, course)
                payload = {
                    "type": "done", "answer": social, "source_quote": "",
                    "sources": [], "web_sources": [], "basis": "",
                    "web_search": {"attempted": False, "available": False, "provider": "Yahoo Search"},
                }
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

            response = StreamingHttpResponse(social_events(), content_type="text/event-stream")
            response["Cache-Control"] = "no-cache"
            response["X-Accel-Buffering"] = "no"
            return response
    effective_only_course = course
    if (course is not None and mode == "tutor" and scope == "course"
            and not is_course_relevant(details, history, course.content or "")):
        # Question unrelated to the selected course: search the whole
        # library (+ general/web) instead of forcing this course.
        effective_only_course = None
    shared = None
    course_text = None
    if mode == "teach_back":
        course_text = course_context(course, "teach_back", details)
    if course is not None and (mode == "teach_back" or scope == "course"):
        from .learning import shared_learning_context

        shared = shared_learning_context(request.user, course) or None

    def events():
        validated = None
        web_status = {"attempted": False, "available": False, "provider": "Yahoo Search"}
        try:
            if mode == "teach_back":
                stream = run_teachback_stream(
                    course_text, language, details=details, history=history,
                    service=get_service("teach_back"), shared_context=shared,
                )
            else:
                passages = retrieve_library_passages(
                    request.user, details, current_course=course, history=history,
                    only_course=effective_only_course if scope == "course" else None,
                )
                web_results, web_status = _web_results_for(details)
                stream = run_global_tutor_stream(
                    passages, web_results, language, details=details, history=history,
                    service=get_service("tutor"), shared_context=shared,
                )
            client_gone = False
            while True:
                try:
                    delta = next(stream)
                except StopIteration as done:
                    validated = done.value
                    break
                if client_gone:
                    continue
                try:
                    yield f"data: {json.dumps({'type': 'delta', 'text': delta}, ensure_ascii=False)}\n\n"
                except GeneratorExit:
                    # Browser closed/refreshed mid-stream: keep consuming the
                    # provider stream (without yielding again) so the
                    # validated result below is still persisted exactly once.
                    client_gone = True
        except GroqError as exc:
            if not client_gone:
                yield ("data: " + json.dumps({
                    "type": "error", "code": exc.code, "message": str(exc),
                    "retry_after": exc.retry_after, "kind": exc.rate_limit_kind,
                }, ensure_ascii=False) + "\n\n")
            return
        except (ValueError, TypeError) as exc:
            if not client_gone:
                yield ("data: " + json.dumps({
                    "type": "error", "code": "invalid_input", "message": str(exc),
                }, ensure_ascii=False) + "\n\n")
            return
        if mode == "teach_back":
            session = None
            if data.get("session_id"):
                try:
                    session = TeachBackSession.objects.filter(
                        id=uuid.UUID(str(data["session_id"])), user=request.user).first()
                except (ValueError, TypeError, AttributeError):
                    session = None
            if session is None:
                session = TeachBackSession.objects.create(
                    user=request.user, course=course, language=language, state="active", turn_count=0)
            turn_number = (session.turn_records.last().turn_number + 1) if session.turn_records.exists() else 1
            TeachBackTurn.objects.create(session=session, turn_number=turn_number, role="student", content=details, source_quotes=[])
            TeachBackTurn.objects.create(
                session=session, turn_number=turn_number, role="ai", content=validated.get("answer", ""),
                source_quotes=[validated.get("source_quote", "")] if validated.get("source_quote") else [],
                feedback=validated.get("feedback", ""), follow_up_question=validated.get("follow_up_question", ""))
            session.turn_count = session.turn_records.filter(role="student").count()
            evaluation = {"feedback": validated.get("feedback", ""), "follow_up_question": validated.get("follow_up_question", ""), "provisional": True}
            session.evaluation = json.dumps(evaluation, ensure_ascii=False)
            session.save(update_fields=["turn_count", "evaluation"])
            sources = []
            if validated.get("source_quote"):
                refs = validated.get("source_refs") or []
                from .global_tutor import _source_meta_full, unit_kind_for_format

                meta = _source_meta_full(
                    course.content or "", validated["source_quote"],
                    unit_kind_for_format(getattr(course, "source_format", "pdf")))
                sources.append({
                    "kind": "course", "ref": refs[0] if refs else "",
                    "course_id": str(course.id), "course_title": course.title,
                    "chapter": meta["chapter"], "page": meta["page"],
                    "unit": meta["unit"], "row": meta["row"],
                    "excerpt": validated["source_quote"],
                })
            payload = {
                "type": "done", "answer": validated.get("answer", ""),
                "source_quote": validated.get("source_quote", ""),
                "feedback": validated.get("feedback", ""),
                "follow_up_question": validated.get("follow_up_question", ""),
                "session_id": str(session.id), "turn_count": session.turn_count,
                "evaluation": evaluation, "sources": sources,
                "web_sources": [], "basis": validated.get("basis") or ("course" if sources else "general"),
                "web_search": web_status,
            }
            if not client_gone:
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            return
        _persist_global_tutor_message(request.user, details, validated)
        payload = {"type": "done", **_tutor_done_payload(validated, web_status)}
        if not client_gone:
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    response = StreamingHttpResponse(events(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


@require_POST
@authenticated
def follow_ups(request):
    return _execute(request, "follow_ups")


@require_http_methods(["GET", "POST"])
@authenticated
def recommendations(request):
    if request.method == "GET":
        try:
            course = owned_course(request.user, uuid.UUID(request.GET.get("course_id", "")))
        except (ValueError, TypeError, AttributeError):
            course = None
        if course is None:
            return _error("invalid_input", "Provide a valid course_id from course analysis.", 400)
        language = request.GET.get("language") or profile_for(request.user).language
        kind = request.GET.get("kind") or "recommendations"
        if kind not in ("recommendations", "weaknesses", "study_plan"):
            return _error("invalid_input", "kind must be recommendations, weaknesses or study_plan.", 400)
        fingerprint = _recommendations_fingerprint(request.user, course, language, kind)
        cached = RecommendationCache.objects.filter(
            user=request.user, course=course, kind=kind, fingerprint=fingerprint).first()
        if cached is None:
            return JsonResponse({"items": None, "cached": False, "course_id": str(course.id), "kind": kind})
        return JsonResponse({
            "items": cached.items, "cached": True,
            "generated_at": cached.updated_at.isoformat(),
            "course_id": str(course.id), "language": language, "kind": kind,
        })
    return _execute(request, "recommendations")
