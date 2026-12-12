"""Resumable, course-grounded processing of long documents."""

import re
import unicodedata
from datetime import timedelta

from django.utils import timezone

from .groq import GroqError, get_service
from .models import Course, Quiz, QuizGenerationJob
from .premium import award
from .workflows import MAX_COURSE_CHARS, run_task

# Leave room in an 8k-token/minute Groq tier for prompts and JSON output.
SECTION_CHARS = min(4000, MAX_COURSE_CHARS)
TRANSIENT_ERRORS = {"timeout", "network_error", "provider_error", "response_truncated"}


def course_sections(text, size=SECTION_CHARS):
    """Split source text into request-sized sections, without rewriting it."""
    sections = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = max(text.rfind("\n", start + size // 2, end),
                           text.rfind(" ", start + size // 2, end))
            if boundary >= 0:
                end = boundary + 1
        part = text[start:end]
        if part.strip():
            sections.append(part)
        start = end
    return sections


def course_context(course, kind, details="", section_index=None):
    """Use contiguous original text; never feed an arbitrarily truncated document to Groq.

    ``section_index`` (quiz jobs) rotates through sections batch by batch so
    entire-course quizzes actually cover the whole document instead of
    repeatedly sampling one section.
    """
    if len(course.content) <= MAX_COURSE_CHARS:
        return course.content
    parts = course_sections(course.content)
    if section_index is not None:
        return parts[section_index % len(parts)]
    if kind == "quiz" and not details.strip():
        index = course.quizzes.count() % len(parts)
    else:
        terms = set(re.findall(r"\w{3,}", details.casefold()))
        index = max(range(len(parts)), key=lambda i: sum(part_term in terms for part_term in
                    set(re.findall(r"\w{3,}", parts[i].casefold()))))
    if len(parts) > 1:
        start = min(index, len(parts) - 2)
        combined = "".join(parts[start:start + 2])
        if len(combined) <= MAX_COURSE_CHARS:
            return combined
    return parts[index]


def assemble_analysis(parts):
    """Keep every section's summary and original citations; do not invent a whole-course synthesis."""
    sections = [{
        "number": index + 1, "summary": part["summary"], "source_quote": part["source_quote"],
    } for index, part in enumerate(parts)]
    def dedupe(items):
        seen, out = set(), []
        for item in items:
            key = unicodedata.normalize("NFKC", str(item.get("title", ""))).casefold().strip()
            if key and key in seen:
                continue
            seen.add(key)
            out.append(item)
        return out
    def dedupe_terms(items):
        seen, out = set(), []
        for item in items:
            key = unicodedata.normalize("NFKC", str(item.get("term", ""))).casefold().strip()
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(item)
        return out

    return {
        "summary": "\n\n".join(f"Section {item['number']}: {item['summary']}" for item in sections),
        "source_quote": sections[0]["source_quote"],
        "sections": sections,
        "concepts": dedupe([item for part in parts for item in part["concepts"]]),
        "revision_notes": dedupe([item for part in parts for item in part["revision_notes"]]),
        "key_definitions": dedupe_terms(
            [item for part in parts for item in (part.get("key_definitions") or [])]),
    }


SECTION_CONCURRENCY = 2


def _extract_course_text(course):
    """Background extraction stage for uploaded PDFs awaiting text:
    digital extraction plus OCR for scanned pages, with per-page progress.
    Returns True when course.content is populated and ready to analyze."""
    import hashlib
    import os

    from pypdf import PdfReader

    from .views import _extract_pdf_sections, _ocr_languages

    course.analysis_state = "extracting"
    course.analysis_error = ""
    course.save(update_fields=["analysis_state", "analysis_error"])
    try:
        reader = PdfReader(course.source_pdf_path)
        total_pages = len(reader.pages)

        def _progress(done, total):
            course.analysis_progress = done
            course.analysis_total = total
            course.save(update_fields=["analysis_progress", "analysis_total"])

        sections, unreadable, _ocr = _extract_pdf_sections(
            reader, course.source_pdf_path, _ocr_languages(course.language), on_progress=_progress)
        text = "\n".join(sections)
        readable = [s for s in sections if s.strip() and not s.strip().startswith("[Page ")]
        if not readable:
            raise ValueError("no readable text could be extracted")
        content_hash = hashlib.sha256(text.strip().encode()).hexdigest()
        existing = (
            Course.objects.filter(owner=course.owner, content_hash=content_hash)
            .exclude(pk=course.pk).first()
        )
        if existing is not None and existing.analysis_state == "ready":
            course.analysis = existing.analysis
            course.analysis_state = "ready"
            course.analysis_progress = existing.analysis_total
            course.analysis_total = existing.analysis_total
            course.content = text
            course.content_hash = content_hash
            course.save(update_fields=[
                "analysis", "analysis_state", "analysis_progress", "analysis_total", "content", "content_hash"])
            _remove_source_file(course)
            return False  # already analyzed elsewhere; nothing to do
        course.content = text
        course.content_hash = content_hash
        course.analysis_parts = []
        course.analysis_progress = 0
        course.analysis_total = len(course_sections(text))
        course.analysis_state = "processing"
        course.save(update_fields=[
            "content", "content_hash", "analysis_parts", "analysis_progress",
            "analysis_total", "analysis_state",
        ])
        _remove_source_file(course)
        return True
    except Exception as exc:
        course.analysis_state = "failed"
        course.analysis_error = str(exc)[:250]
        course.save(update_fields=["analysis_state", "analysis_error"])
        return False


def _remove_source_file(course):
    import os

    if course.source_pdf_path:
        try:
            os.unlink(course.source_pdf_path)
        except OSError:
            pass
        course.source_pdf_path = ""
        course.save(update_fields=["source_pdf_path"])


def process_course(course, *, service=None):
    """Process one queued course, persisting progress after each validated batch.

    Independent sections run up to SECTION_CONCURRENCY at a time; the shared
    quota scheduler gates every request, so concurrency only happens when
    provider quota safely permits. Only the contiguous completed prefix is
    persisted, so interruptions resume without duplicating saved work.
    Courses uploaded as PDFs first pass through the extraction stage
    (digital text + OCR for scanned pages) with per-page progress.
    """
    from concurrent.futures import ThreadPoolExecutor

    if not course.content and course.source_pdf_path:
        if not _extract_course_text(course):
            return
    parts = course_sections(course.content, size=course.analysis_chunk_chars)
    client = service or get_service("analysis")
    completed = list(course.analysis_parts or [])
    while len(completed) < len(parts):
        batch_indexes = list(range(len(completed), min(len(completed) + SECTION_CONCURRENCY, len(parts))))

        def work(index):
            try:
                return index, run_task("analysis", parts[index], course.language, service=client)
            except GroqError as exc:
                return index, exc

        results = {}
        with ThreadPoolExecutor(max_workers=SECTION_CONCURRENCY) as executor:
            for index, outcome in executor.map(work, batch_indexes):
                results[index] = outcome
        # Persist contiguous successes first (resume-safe progress).
        added = False
        for index in batch_indexes:
            outcome = results[index]
            if isinstance(outcome, GroqError):
                break
            completed.append(outcome)
            added = True
        if added:
            course.analysis_parts = completed
            course.analysis_progress = len(completed)
            course.analysis_retry_count = 0
            course.analysis_error = ""
            course.save(update_fields=["analysis_parts", "analysis_progress", "analysis_retry_count", "analysis_error"])
        errors = [results[i] for i in batch_indexes if isinstance(results[i], GroqError)]
        if errors:
            exc = errors[0]
            if exc.code in ("rate_limited", "quota_deferred"):
                delay = exc.retry_after or 30
                course.analysis_state = "queued"
                course.analysis_retry_at = timezone.now() + timedelta(seconds=delay)
                course.analysis_error = f"Waiting for Groq quota; retry in about {delay} seconds."
            elif exc.code in TRANSIENT_ERRORS and course.analysis_retry_count < 3:
                course.analysis_retry_count += 1
                course.analysis_state = "queued"
                course.analysis_retry_at = timezone.now() + timedelta(seconds=30 * course.analysis_retry_count)
                course.analysis_error = "Temporary Groq interruption; the saved sections will be resumed."
            else:
                course.analysis_state = "failed"
                course.analysis_error = str(exc)[:250]
            course.save(update_fields=["analysis_state", "analysis_retry_at", "analysis_error", "analysis_retry_count"])
            return

    course.analysis = assemble_analysis(course.analysis_parts)
    course.analysis_state = "ready"
    course.analysis_error = ""
    course.save(update_fields=["analysis", "analysis_state", "analysis_error"])
    award(course.owner, f"course:{course.id}", 20)


def _quiz_job_details(job, focus_concept=None):
    parts = [job.details or ""]
    if job.concepts:
        parts.append("Focus concepts: " + ", ".join(job.concepts))
    if focus_concept:
        parts.append(
            f"Focus this batch on the concept '{focus_concept}': create questions about "
            "aspects of this concept that none of the already generated questions cover."
        )
    if job.questions:
        listed = "; ".join(f'"{q.get("question", "")[:60]}"' for q in job.questions[-50:])
        parts.append(f"Do not repeat these already generated questions: {listed[:1200]}")
    return "\n".join(p for p in parts if p).strip()[:3900]


def _coverage_titles(course, job):
    """Ordered concept titles for pre-planned batch coverage."""
    if job.concepts:
        return list(job.concepts)
    titles = []
    analysis = course.analysis or {}
    if isinstance(analysis, dict):
        titles += [c.get("title") for c in analysis.get("concepts", []) if isinstance(c, dict) and c.get("title")]
    from .models import CourseConcept

    titles += list(CourseConcept.objects.filter(course=course).order_by("title").values_list("title", flat=True))
    return list(dict.fromkeys(titles))[:14]


def _least_covered_concept(course, questions):
    """Concept title (analysis/DNA) least token-covered by existing questions."""
    from .learning import _tokens

    titles = []
    analysis = course.analysis or {}
    if isinstance(analysis, dict):
        titles += [c.get("title") for c in analysis.get("concepts", []) if isinstance(c, dict) and c.get("title")]
    from .models import CourseConcept

    titles += list(CourseConcept.objects.filter(course=course).values_list("title", flat=True))
    titles = list(dict.fromkeys(titles))
    if not titles:
        return None
    covered = set()
    for q in questions or []:
        covered |= _tokens(q.get("question", ""))
    return min(titles, key=lambda t: (len(_tokens(t) & covered), titles.index(t)))


def _normalized(text):
    import re as _re
    return _re.sub(r"\s+", " ", (text or "")).casefold().strip()


def process_quiz_job(job, *, service=None):
    """Generate a quiz job batch-by-batch, persisting progress after each batch.

    Uses ONLY the quiz-generation feature key (via run_task("quiz", ...)).
    Rate limits reschedule ONLY this job (per-feature cooldown); other
    features (tutor, analysis, ...) are unaffected. Resumable: questions
    already saved on the job are kept and never regenerated.
    """
    from .learning import shared_learning_context

    client = service or get_service("quiz")
    job.questions = list(job.questions or [])
    course = job.course
    seed = " ".join(job.concepts or []) + " " + (job.details or "")
    shared = shared_learning_context(job.owner, course) or None
    seen = {_normalized(q.get("question")) for q in (job.questions or [])}
    job.status = "processing"
    job.error = ""
    job.save(update_fields=["status", "error", "updated_at"])
    from .workflows import dynamic_quiz_batch_size

    rounds = 0
    zero_streak = 0
    while len(job.questions or []) < job.requested_count:
        job.refresh_from_db()
        if job.status == "cancelled":
            return  # user cancelled; saved questions stay on the job for resume
        rounds += 1
        if rounds > 20:
            job.status = "failed"
            job.error = "Could not generate enough unique grounded questions; please try again."
            job.save(update_fields=["status", "error", "updated_at"])
            return
        # Rotate source sections across batches for entire-course coverage;
        # focused coverage (chosen/weak concepts) keeps keyword retrieval.
        if job.concepts:
            course_text = course_context(course, "quiz", seed)
        else:
            course_text = course_context(
                course, "quiz", seed, section_index=(len(job.questions) // 5) + zero_streak,
            )
        batch = dynamic_quiz_batch_size(
            job.requested_count - len(job.questions or []),
            getattr(client, "_max_completion_tokens", None), len(course_text),
        )
        focus = _least_covered_concept(course, job.questions) if zero_streak > 0 else None
        try:
            result = run_task(
                "quiz", course_text, job.language or course.language or "en",
                details=_quiz_job_details(job, focus_concept=focus), service=client,
                shared_context=shared, question_count=batch,
                difficulty=job.difficulty or "mixed", coverage=job.coverage or "entire_course",
                concepts=_coverage_titles(course, job) or None,
            )
        except GroqError as exc:
            # Re-check cancellation before any state save: a cancel that
            # landed during the provider call must not be overwritten back
            # to queued/failed by this (now stale) worker.
            job.refresh_from_db()
            if job.status == "cancelled":
                return
            if exc.code in ("rate_limited", "quota_deferred"):
                # Provider quota cycles must not consume the transient-failure
                # budget: a long job may legitimately wait out many cooldowns.
                delay = exc.retry_after or 30
                job.status = "queued"
                job.retry_at = timezone.now() + timedelta(seconds=delay)
                kind_label = getattr(exc, "rate_limit_kind", None) or "rate limit"
                job.error = f"Waiting for quiz-generation {kind_label} quota; retry in about {delay} seconds."
            elif exc.code in TRANSIENT_ERRORS and job.attempts < 3:
                job.attempts += 1
                job.status = "queued"
                job.retry_at = timezone.now() + timedelta(seconds=30 * job.attempts)
                job.error = "Temporary interruption; generation will resume from saved questions."
            else:
                job.status = "failed"
                job.error = str(exc)[:250]
            job.save(update_fields=["status", "error", "retry_at", "attempts", "updated_at"])
            return
        added = 0
        for item in result.get("questions", []):
            key = _normalized(item.get("question"))
            if key not in seen:
                seen.add(key)
                job.questions.append(item)
                added += 1
        fresh_questions = list(job.questions or [])
        job.refresh_from_db()
        if job.status == "cancelled":
            return
        job.questions = fresh_questions[: job.requested_count]
        job.generated_count = len(job.questions)
        if added:
            job.attempts = 0  # progress resets the transient-failure budget
        job.save(update_fields=["questions", "generated_count", "attempts", "updated_at"])
        if added == 0:
            # Provider repeated itself (small/easy saturation): rotate to the
            # next section and retry a few times before failing the job.
            zero_streak += 1
            if zero_streak >= 5:
                job.status = "failed"
                job.error = "Generation stalled: the provider returned only duplicate questions."
                job.save(update_fields=["status", "error", "updated_at"])
                return
            continue
        zero_streak = 0
    fresh_questions = list(job.questions or [])
    job.refresh_from_db()
    if job.status == "cancelled":
        return
    job.questions = fresh_questions
    quiz = Quiz.objects.create(course=course, questions=job.questions)
    job.quiz = quiz
    job.status = "ready"
    job.generated_count = len(job.questions)
    job.error = ""
    job.save(update_fields=["quiz", "status", "generated_count", "error", "updated_at"])
