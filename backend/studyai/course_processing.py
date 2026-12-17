"""Resumable, course-grounded processing of long documents."""

import re
import unicodedata
from datetime import timedelta

from django.utils import timezone

from .groq import GroqError, get_service
from .models import Course, Quiz, QuizGenerationJob
from .premium import award
from .workflows import MAX_COURSE_CHARS, MAX_DOCUMENT_CHARS, run_task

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


def _extract_course_text(course):
    """Background extraction stage for uploaded PDFs awaiting text:
    digital extraction plus OCR for scanned pages, with per-page progress.
    Returns True when course.content is populated and ready to analyze."""
    import hashlib
    import os

    from pypdf import PdfReader

    from .source_storage import materialize, read_source_bytes
    from .views import _extract_pdf_sections, _ocr_languages

    # Bounded extraction attempts: if the worker keeps dying mid-extraction
    # (e.g. container OOM), resumes are counted and the course eventually
    # fails with a clear, actionable error instead of looping forever and
    # re-spending OCR/CPU on every restart. First attempt (no checkpoint,
    # no progress) is not counted.
    _prior_parts = list(getattr(course, "extraction_parts", None) or [])
    _resuming = bool(_prior_parts) or (course.analysis_progress or 0) > 0
    if _resuming:
        course.analysis_retry_count = (course.analysis_retry_count or 0) + 1
        if course.analysis_retry_count > 5:
            course.analysis_state = "failed"
            course.analysis_error = (
                "This document's pages could not be read on the server after "
                "several attempts. Try a text-based PDF, a clearer scan, or "
                "split the document into smaller parts.")
            course.analysis_error_code = "unreadable_document"
            course.save(update_fields=[
                "analysis_state", "analysis_error", "analysis_error_code",
                "analysis_retry_count"])
            return False

    course.analysis_state = "extracting"
    course.analysis_error = ""
    course.analysis_error_code = ""
    course.save(update_fields=["analysis_state", "analysis_error", "analysis_error_code",
                               "analysis_retry_count"])
    _cleanup = lambda: None
    try:
        # Remote (Supabase) sources are materialized to a temp file for
        # pypdf; local paths are used in place. Cleanup runs on every exit.
        local_path, _cleanup = materialize(course.source_pdf_path)
        if (getattr(course, "source_format", "pdf") or "pdf") == "image":
            from .document_extraction import extract_document as _extract_doc

            raw = read_source_bytes(course.source_pdf_path)
            text = _extract_doc(
                raw, os.path.basename(course.source_pdf_path),
                langs=_ocr_languages(course.language))["text"]
            readable = [text] if text.strip() else []
            if not readable:
                raise ValueError("no readable text could be extracted")
        else:
            reader = PdfReader(local_path)
            if getattr(reader, "is_encrypted", False) is True:
                from .document_extraction import DocumentError

                raise DocumentError(
                    "protected_document", "This PDF is password-protected.")
            total_pages = len(reader.pages)

            def _progress(done, total):
                course.analysis_progress = done
                course.analysis_total = total
                course.save(update_fields=["analysis_progress", "analysis_total"])

            # Resume from the persisted per-page checkpoint when present:
            # finished pages (including OCR'd ones) are never redone after
            # a restart, so displayed progress is monotonic.
            _completed = {i: t for i, t in enumerate(_prior_parts) if isinstance(t, str)}
            _parts = list(_prior_parts)

            def _on_page(index, page_text):
                while len(_parts) <= index:
                    _parts.append(None)
                _parts[index] = page_text
                course.extraction_parts = list(_parts)
                course.save(update_fields=["extraction_parts"])

            sections, unreadable, _ocr = _extract_pdf_sections(
                reader, local_path, _ocr_languages(course.language),
                on_progress=_progress, allow_rapidocr=True,
                completed=_completed, on_page=_on_page)
            # Form-feed between pages preserves page numbers for citations.
            text = "\f".join(sections)
            readable = [s for s in sections if s.strip() and not s.strip().startswith("[Page ")]
            if not readable:
                raise ValueError("no readable text could be extracted")
        if len(text) > MAX_DOCUMENT_CHARS:
            from .document_extraction import DocumentError

            raise DocumentError(
                "document_too_large",
                f"Extracted text exceeds {MAX_DOCUMENT_CHARS:,} characters.")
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
            course.extraction_parts = []
            course.save(update_fields=[
                "analysis", "analysis_state", "analysis_progress", "analysis_total", "content", "content_hash",
                "extraction_parts"])
            _remove_source_file(course)
            _cleanup()
            return False  # already analyzed elsewhere; nothing to do
        course.content = text
        course.content_hash = content_hash
        course.analysis_parts = []
        course.extraction_parts = []
        course.analysis_progress = 0
        course.analysis_total = len(course_sections(text))
        course.analysis_state = "processing"
        course.save(update_fields=[
            "content", "content_hash", "analysis_parts", "analysis_progress",
            "analysis_total", "analysis_state", "extraction_parts",
        ])
        _remove_source_file(course)
        _cleanup()
        return True
    except Exception as exc:
        _cleanup()
        import logging

        from .document_extraction import DocumentError

        logging.getLogger(__name__).exception("Course extraction failed")
        if isinstance(exc, DocumentError):
            code = exc.code
        elif isinstance(exc, ValueError):
            code = "unreadable_document"
        else:
            code = "corrupted_document"
        course.analysis_state = "failed"
        course.analysis_error = str(exc)[:250]
        course.analysis_error_code = code
        course.save(update_fields=["analysis_state", "analysis_error", "analysis_error_code"])
        return False


def _remove_source_file(course):
    from .source_storage import delete_source

    if course.source_pdf_path:
        delete_source(course.source_pdf_path)
        course.source_pdf_path = ""
        course.save(update_fields=["source_pdf_path"])


def process_course(course, *, service=None):
    """Process one queued course, persisting progress after each validated batch.

    Process and persist one section at a time. A later failure must never
    discard a successful section or spend quota on work that cannot be saved.
    Courses uploaded as PDFs first pass through the extraction stage
    (digital text + OCR for scanned pages) with per-page progress.
    """
    if not course.content and course.source_pdf_path:
        if not _extract_course_text(course):
            return
    parts = course_sections(course.content, size=course.analysis_chunk_chars)
    client = service or get_service("analysis")
    completed = list(course.analysis_parts or [])
    while len(completed) < len(parts):
        try:
            outcome = run_task("analysis", parts[len(completed)], course.language, service=client)
        except GroqError as exc:
            if exc.code in ("rate_limited", "quota_deferred", "quota_exceeded"):
                delay = max(30, exc.retry_after or 0)
                course.analysis_state = "queued"
                course.analysis_retry_at = timezone.now() + timedelta(seconds=delay)
                course.analysis_error_code = exc.code
                reason = "provider rate limit" if exc.code == "rate_limited" else "scheduler reserve"
                course.analysis_error = f"Waiting for {reason}; retry in about {delay} seconds."
            elif exc.code in TRANSIENT_ERRORS and course.analysis_retry_count < 3:
                course.analysis_retry_count += 1
                course.analysis_state = "queued"
                course.analysis_retry_at = timezone.now() + timedelta(
                    seconds=min(30 * (2 ** (course.analysis_retry_count - 1)), 600))
                course.analysis_error_code = "provider_error"
                course.analysis_error = "Temporary Groq interruption; the saved sections will be resumed."
            elif exc.code in ("invalid_response", "invalid_json", "ungrounded_citation") \
                    and course.analysis_retry_count < 3:
                # A chunk the provider answered poorly (e.g. no concepts
                # for a thin section) retries through the router once or
                # twice — another provider/model may serve it — instead
                # of failing the whole course on the first bad chunk.
                course.analysis_retry_count += 1
                course.analysis_state = "queued"
                course.analysis_retry_at = timezone.now() + timedelta(
                    seconds=min(30 * (2 ** (course.analysis_retry_count - 1)), 600))
                course.analysis_error_code = "invalid_json"
                course.analysis_error = "A section needed another attempt; analysis will resume from saved sections."
            else:
                course.analysis_state = "failed"
                course.analysis_error_code = exc.code
                course.analysis_error = str(exc)[:250]
            course.save(update_fields=["analysis_state", "analysis_retry_at", "analysis_error", "analysis_error_code", "analysis_retry_count"])
            return
        completed.append(outcome)
        course.analysis_parts = completed
        course.analysis_progress = len(completed)
        course.analysis_retry_count = 0
        course.analysis_error = ""
        course.analysis_error_code = ""
        course.save(update_fields=["analysis_parts", "analysis_progress", "analysis_retry_count", "analysis_error", "analysis_error_code"])

    course.analysis = assemble_analysis(course.analysis_parts)
    course.analysis_state = "ready"
    course.analysis_error = ""
    course.analysis_error_code = ""
    course.save(update_fields=["analysis", "analysis_state", "analysis_error"])
    award(course.owner, f"course:{course.id}", 20)


# Fixed per-request overhead (system prompt + batch instruction + already-
# generated list) in characters, counted by the scheduler gate estimate.
QUIZ_FIXED_OVERHEAD_CHARS = 2600


def _quiz_est_tokens(context_chars, ask, details_chars=0):
    """Scheduler-style cost estimate for one quiz request.

    MUST mirror the gate that actually admits the request
    (`GroqService._estimated_tokens` + `QuotaScheduler.before_request`):
    input at ~2.5 chars/token (conservative_token_estimate), output capped
    at 2,000. The previous /3.5 estimate with an 1,800-char allowance
    systematically under-estimated real prompts, so the gate deferred
    batches the worker believed fit — in the worst case reserve+est
    exceeded the whole per-minute bucket and every batch waited out the
    600 s starvation guard.
    """
    input_chars = int(context_chars or 0) + int(details_chars or 0) + QUIZ_FIXED_OVERHEAD_CHARS
    # Output component mirrors GroqService._estimated_tokens' quiz cap.
    return int(input_chars / 2.5) + min(600 + int(ask) * 320, 1600)


def _best_remaining_tokens(client):
    """Best remaining-token snapshot across the client's model chain, or
    None when unknown (mock/test clients, DB unavailable). Refills are
    applied first so a just-reset bucket is seen at its true level."""
    try:
        chain = client._model_chain()
    except Exception:
        return None
    if not isinstance(chain, (list, tuple)) or not chain or not all(isinstance(m, str) and m for m in chain):
        return None
    try:
        from django.conf import settings

        from .ai_scheduler import get_scheduler

        scheduler = get_scheduler()
        best = None
        for model in chain:
            try:
                scheduler._refill_db(model)
                snap = scheduler.snapshot(model=model)
            except Exception:
                continue
            remaining = snap.get("remaining_tokens")
            if remaining is None:
                remaining = snap.get("limit_tokens")
            if remaining is None:
                continue
            # A model that recently 429'd on a request of est E does not
            # currently have its nominal remaining available: cap the
            # effective budget just below E so adaptive sizing shrinks the
            # next request under the size the provider just rejected.
            try:
                import time as _time

                state = client._state(model) or {}
                if state.get("cooldown_until", 0) > _time.monotonic() and state.get("cooldown_est"):
                    remaining = min(int(remaining), max(0, int(state["cooldown_est"]) - 1))
            except Exception:
                pass
            best = int(remaining) if best is None else max(best, int(remaining))
        return best
    except Exception:
        return None


def _adaptive_quiz_batch(default_batch, context_chars, best_remaining, reserve, details_chars=0):
    """Choose (ask, context_cap) fitting the reserve-protected token budget.

    Prefers the largest batch whose estimated cost leaves the interactive
    reserve intact; otherwise shrinks the batch and then the context window
    (never below a minimal viable slice) so a small request can still fit
    the provider bucket when the scheduler gate opens. ``context_cap`` is
    None when the full context fits."""
    default_batch = max(1, int(default_batch or 1))
    if best_remaining is None:
        return default_batch, None
    remaining = int(best_remaining)
    reserve = int(reserve or 0)
    for ask in range(default_batch, 0, -1):
        if reserve + _quiz_est_tokens(context_chars, ask, details_chars) <= remaining:
            return ask, None
        output_tokens = min(600 + ask * 320, 1600)
        budget_tokens = remaining - reserve - output_tokens
        if budget_tokens <= 0:
            continue
        # Largest context slice whose gate estimate fits the same budget.
        cap = int(budget_tokens * 2.5) - QUIZ_FIXED_OVERHEAD_CHARS - int(details_chars or 0)
        if cap >= 1200:
            return ask, int(cap)
    return 1, 1500


def _slice_context_window(text, cap, done):
    """Verbatim rotating window of at most ``cap`` chars from ``text``.

    The slice is always an exact substring of the course text (passage-ID
    grounding is unaffected); the window rotates with progress so repeated
    small batches still cover the whole section instead of its first page."""
    if not text or cap is None or len(text) <= cap:
        return text
    windows = (len(text) + cap - 1) // cap
    start = (int(done or 0) % max(1, windows)) * cap
    end = min(len(text), start + cap)
    if end < len(text):
        boundary = text.rfind("\n", start + cap // 2, end)
        if boundary > start:
            end = boundary
    return text[start:end]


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

    # Quiz jobs are always user-initiated and watched (the UI polls
    # them), so every batch runs at interactive priority: the scheduler
    # reserve must not make questions wait for a near-full bucket refill
    # (measured: first questions at 9.9s with batch 1 interactive, but
    # background-priority batches 2+ still deferred ~60s each under TPM
    # pressure). Provider 429s still fall through the chain instantly.
    client = service or get_service("quiz", priority=0)
    job.refresh_from_db()
    if job.status in ("ready", "cancelled"):
        return  # finalized (e.g. student started with available questions) or cancelled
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
        if job.status in ("cancelled", "ready"):
            return  # user cancelled, or quiz was finalized with available questions
        rounds += 1
        if rounds > max(24, int(job.requested_count or 0) * 2 + 10):
            job.status = "failed"
            job.error = "Could not generate enough unique grounded questions; please try again."
            job.save(update_fields=["status", "error", "updated_at"])
            return
        # Rotate source sections across batches for entire-course coverage
        # (one section per round, modulo course_context); focused coverage
        # (chosen/weak concepts) keeps keyword retrieval. Measured live:
        # one section (~4,000 chars) per batch fits the per-minute token
        # bucket; a whole-course single request does not.
        if job.concepts:
            course_text = course_context(course, "quiz", seed)
        else:
            course_text = course_context(
                course, "quiz", seed, section_index=(rounds - 1) + zero_streak,
            )
        batch = dynamic_quiz_batch_size(
            job.requested_count - len(job.questions or []),
            getattr(client, "_max_completion_tokens", None), len(course_text),
        )
        if not job.questions:
            # First batch small by design: first useful questions should
            # appear within seconds (the 60s rule finalizes with what
            # exists), then later batches fill the requested count.
            batch = min(batch, 5)
        focus = _least_covered_concept(course, job.questions) if zero_streak > 0 else None
        details_text = _quiz_job_details(job, focus_concept=focus)
        # Quota-adaptive sizing: under a drained token bucket, shrink the
        # batch (and, if needed, the context window) so the request fits the
        # reserve-protected budget instead of deferring forever at 0/N.
        # Every successful iteration is persisted below before the next call.
        from django.conf import settings as dj_settings

        ask, context_cap = _adaptive_quiz_batch(
            batch, len(course_text), _best_remaining_tokens(client),
            int(getattr(dj_settings, "AI_INTERACTIVE_TOKEN_RESERVE", 2500) or 0),
            details_chars=len(details_text),
        )
        batch = ask
        if context_cap is not None:
            if job.concepts:
                course_text = course_context(
                    course, "quiz", seed,
                    section_index=(len(job.questions or []) + zero_streak),
                )
            course_text = _slice_context_window(course_text, context_cap, len(job.questions or []))
        try:
            result = run_task(
                "quiz", course_text, job.language or course.language or "en",
                details=details_text, service=client,
                shared_context=shared, question_count=batch,
                difficulty=job.difficulty or "mixed", coverage=job.coverage or "entire_course",
                concepts=_coverage_titles(course, job) or None,
            )
        except GroqError as exc:
            # Re-check cancellation before any state save: a cancel that
            # landed during the provider call must not be overwritten back
            # to queued/failed by this (now stale) worker.
            job.refresh_from_db()
            if job.status in ("cancelled", "ready"):
                return
            if exc.code in ("rate_limited", "quota_deferred", "quota_exceeded"):
                # Provider quota cycles must not consume the transient-failure
                # budget: a long job may legitimately wait out many cooldowns.
                # quota_exceeded (incl. daily exhaustion) previously fell to
                # the failed branch below, so Resume re-failed instantly with
                # the identical quota error in a loop until the window reset
                # (observed live: resume never progressed; navigating away
                # and back later worked once quota returned).
                delay = max(30, exc.retry_after or 0)
                job.status = "queued"
                job.retry_at = timezone.now() + timedelta(seconds=delay)
                kind_label = (
                    "scheduler reserve" if exc.code == "quota_deferred"
                    else "daily quota" if getattr(exc, "rate_limit_kind", None) == "daily"
                    else getattr(exc, "rate_limit_kind", None) or "rate limit"
                )
                job.error = f"Waiting for quiz-generation {kind_label} quota; retry in about {delay} seconds."
            elif exc.code in ("invalid_response", "ungrounded_citation", "invalid_json") and job.attempts < 3:
                # A batch that produced zero valid questions (bad citations,
                # malformed JSON) must refill from saved progress with a
                # rotated context — not fail a job that may already hold
                # most of its questions. Bounded by the attempts budget,
                # which resets on any progress.
                job.attempts += 1
                job.status = "queued"
                job.retry_at = timezone.now() + timedelta(seconds=30 * job.attempts)
                job.error = "Some generated questions were invalid; generation will resume from saved questions."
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
        if job.status in ("cancelled", "ready"):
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
    if job.status in ("cancelled", "ready"):
        return
    job.questions = fresh_questions
    quiz = Quiz.objects.create(course=course, questions=job.questions)
    job.quiz = quiz
    job.status = "ready"
    job.generated_count = len(job.questions)
    job.error = ""
    job.save(update_fields=["quiz", "status", "generated_count", "error", "updated_at"])
