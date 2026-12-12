"""Resumable, course-grounded processing of long documents."""

import re
import unicodedata
from datetime import timedelta

from django.utils import timezone

from .groq import GroqError, get_service
from .models import Course
from .premium import award
from .workflows import MAX_COURSE_CHARS, run_task

# Leave room in an 8k-token/minute Groq tier for prompts and JSON output.
SECTION_CHARS = min(6000, MAX_COURSE_CHARS)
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


def course_context(course, kind, details=""):
    """Use contiguous original text; never feed an arbitrarily truncated document to Groq."""
    if len(course.content) <= MAX_COURSE_CHARS:
        return course.content
    parts = course_sections(course.content)
    if kind == "quiz":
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
    return {
        "summary": "\n\n".join(f"Section {item['number']}: {item['summary']}" for item in sections),
        "source_quote": sections[0]["source_quote"],
        "sections": sections,
        "concepts": dedupe([item for part in parts for item in part["concepts"]]),
        "revision_notes": dedupe([item for part in parts for item in part["revision_notes"]]),
    }


def process_course(course, *, service=None):
    """Process one queued course, persisting progress after each validated section."""
    parts = course_sections(course.content, size=course.analysis_chunk_chars)
    client = service or get_service()
    for index in range(len(course.analysis_parts), len(parts)):
        try:
            result = run_task("analysis", parts[index], course.language, service=client)
        except GroqError as exc:
            if exc.code == "rate_limited":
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
        course.analysis_parts = [*course.analysis_parts, result]
        course.analysis_progress = index + 1
        course.analysis_retry_count = 0
        course.analysis_error = ""
        course.save(update_fields=["analysis_parts", "analysis_progress", "analysis_retry_count", "analysis_error"])

    course.analysis = assemble_analysis(course.analysis_parts)
    course.analysis_state = "ready"
    course.analysis_error = ""
    course.save(update_fields=["analysis", "analysis_state", "analysis_error"])
    award(course.owner, f"course:{course.id}", 20)
