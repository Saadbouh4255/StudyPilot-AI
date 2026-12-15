"""Local, account-scoped retrieval across all of a student's courses.

Passages are ranked locally and only the most relevant ones are sent to the
model, keeping prompts small. Metadata (course, chapter, page) is derived
from the stored course text; a page number is reported only when the stored
text contains form-feed page breaks.
"""

import re

from .models import Course, TutorAttachment
from .workflows import _passage_index, _support_tokens
from .web_search import needs_web_search, search_web  # noqa: F401  (re-exported for views/tests)

FORMAT_UNIT_KIND = {
    "pdf": "page", "image": "page",
    "pptx": "slide", "odp": "slide",
    "xlsx": "sheet", "ods": "sheet", "csv": "sheet",
}


def unit_kind_for_format(fmt):
    return FORMAT_UNIT_KIND.get(fmt or "", "section")

_HEADING_RE = re.compile(
    r"^(chapter|chapitre|section|partie|part|unit|module)\b", re.IGNORECASE)


def _source_meta_full(text, excerpt, unit_kind="page"):
    """Location metadata for an excerpt inside stored ``text``.

    Units are form-feed separated (pages/slides/sheets/sections). ``page``
    is the 1-based unit index when separators exist; ``row`` is the
    1-based line inside the unit for spreadsheet-like sources.
    """
    text = text or ""
    index = text.find(excerpt) if excerpt else -1
    page = None
    row = None
    chapter = None
    if index >= 0:
        if "\f" in text:
            page = text[:index].count("\f") + 1
        if unit_kind == "sheet":
            unit_start = text.rfind("\f", 0, index) + 1
            row = text[unit_start:index].count("\n") + 1
        chapter_match = re.search(
            r"((?:Chapitre|Chapter|Section|Partie|Module|Unit)\s+[A-Za-zÀ-ÿ0-9-]+)",
            excerpt or "", re.IGNORECASE,
        )
        if chapter_match:
            chapter = chapter_match.group(1).strip()[:120]
        else:
            for line in reversed(text[:index].splitlines()):
                candidate = line.strip().lstrip("#").strip()
                if not (3 <= len(candidate) <= 90) or candidate.endswith((".", ",", ";", ":")):
                    continue
                if _HEADING_RE.match(candidate) or re.search(r"[—-]\\s*(Chapitre|Chapter)\\b", candidate, re.IGNORECASE):
                    chapter = candidate[:120]
                    break
    return {"chapter": chapter, "page": page, "unit": unit_kind, "row": row}


def _source_meta(course, excerpt):
    meta = _source_meta_full(
        getattr(course, "content", "") or "", excerpt,
        unit_kind_for_format(getattr(course, "source_format", "pdf")))
    return meta["chapter"], meta["page"]


def _query_tokens(query, history=None):
    tokens = _support_tokens(query)
    for entry in (history or [])[-4:]:
        if isinstance(entry, dict) and isinstance(entry.get("content"), str):
            tokens |= _support_tokens(entry["content"])
    return tokens


def retrieve_library_passages(user, query, current_course=None, history=None,
                              limit=6, only_course=None):
    """Return ranked course passages for ``query`` from the user's library."""
    tokens = _query_tokens(query, history)
    if not tokens:
        return []
    courses = Course.objects.filter(owner=user, analysis_state="ready")
    if only_course is not None:
        courses = courses.filter(pk=only_course.pk)
    ranked = []
    for course in courses:
        title_tokens = _support_tokens(course.title or "")
        title_boost = 12 * len(tokens & title_tokens)
        for passage_ref, excerpt in _passage_index(course.content or "").items():
            overlap = len(tokens & _support_tokens(excerpt))
            if not overlap and not title_boost:
                continue
            score = overlap * 10 + title_boost
            if current_course is not None and course.pk == current_course.pk:
                score += 3
            ranked.append((score, "course", course, excerpt))
    if only_course is None:
        # Documents attached directly in AI Tutor are part of the same
        # account-scoped library search (unless a single course was asked).
        for attachment in TutorAttachment.objects.filter(user=user):
            title_boost = 12 * len(tokens & _support_tokens(attachment.title or ""))
            for passage_ref, excerpt in _passage_index(attachment.content or "").items():
                overlap = len(tokens & _support_tokens(excerpt))
                if not overlap and not title_boost:
                    continue
                ranked.append((overlap * 10 + title_boost, "attachment", attachment, excerpt))
    ranked.sort(key=lambda item: -item[0])
    passages, seen = [], set()
    for _, source_kind, source, excerpt in ranked:
        key = (source_kind, str(source.pk), excerpt)
        if key in seen:
            continue
        seen.add(key)
        fmt = getattr(source, "source_format", "pdf")
        meta = _source_meta_full(source.content or "", excerpt, unit_kind_for_format(fmt))
        passages.append({
            "ref": f"S{len(passages) + 1}",
            "kind": source_kind,
            "course_id": str(source.pk) if source_kind == "course" else None,
            "attachment_id": str(source.pk) if source_kind == "attachment" else None,
            "course_title": source.title or "",
            "format": fmt,
            "chapter": meta["chapter"],
            "page": meta["page"],
            "unit": meta["unit"],
            "row": meta["row"],
            "excerpt": excerpt,
        })
        if len(passages) >= limit:
            break
    return passages
