# Document formats, OCR, tutor attachments and error contract — design record

Date: 2026-12-13.

## Intent

Students could only upload text-layer PDFs; `c2 - NoSQL.pdf` (48 pages,
17 KB of text) was rejected as "scanned" because 6 title/diagram pages had
<40 extracted chars and the machine has no Tesseract binary. Errors shown
to students were English server strings (or regex-sanitized guesses),
rendered as a fixed bottom-right toast, and uploads cleared the chosen
file even on failure.

## Root causes found

1. Whole-document classification in `analyze()` treated *any* thin
   image-bearing page as "scanned document" → background OCR required →
   rejected when no OCR languages existed, despite a full text layer.
2. Page boundaries were discarded (`"\n".join`), so page citations could
   never be computed (`_source_meta` already counted `\f`).
3. Only PDF was supported; vision was extension-only.
4. No stable error codes: identical failures produced different raw
   messages; worker failures stored raw `str(exc)` in `analysis_error`.
5. No regression tests for classification, formats, or upload errors —
   the mechanism by which fixed features kept breaking.

## Approach chosen

- **Extraction module** (`studyai/document_extraction.py`): magic-byte
  detection first; stdlib ZIP/XML parsers for DOCX/PPTX/XLSX/ODT/ODS/ODP
  (no fragile dependencies), text/Markdown/CSV decoders, image support via
  an OCR abstraction (system Tesseract preferred, RapidOCR fallback —
  pure pip, bundled models; verified on generated French text and a real
  c2 diagram page). Units joined with `\f`; distinct `DocumentError`
  codes (unsupported, too large, corrupted, protected, empty, unreadable,
  OCR unavailable) with server `details` carrying the actual limits.
- **PDF classification**: coverage-based (`_pdf_classification`) —
  scanned-like only when most pages are thin/empty or text is near-absent;
  empty marker pages measure as zero length. Worker gains RapidOCR via
  opt-in `allow_rapidocr=True`; the analyze probe stays OCR-free.
- **All 14 features**: every feature already consumes `Course.content`
  via `course_context`/analysis chunking, so extracted text (any format)
  flows to all of them unchanged; `source_format` drives citation unit
  labels (page/slide/sheet/section + spreadsheet row).
- **Tutor attachments**: `TutorAttachment` model + endpoints; extraction
  on upload (no provider call), passages ranked together with the course
  library in `retrieve_library_passages`. Attachments are per-user,
  deletable from the chat UI, capped at 20.
- **Google Docs/Sheets/Slides**: service-account Drive export when
  `GOOGLE_SERVICE_ACCOUNT_JSON` is configured and the file is shared with
  that account; otherwise a specific "export and upload" error. Exports
  (docx/xlsx/pptx/pdf) upload through the normal pipeline.
- **Error contract**: backend codes + details; frontend
  `localizedError()` maps codes to en/fr/ar copy naming the file, the
  problem and the recovery; `Notice` renders inside the top of `<main>`;
  upload failures render inline in the upload panel with Retry/Remove and
  preserve the chosen file and title. Daily-limit wording only for
  `quota_exceeded`/`kind="daily"`, with a time shown only when the
  provider supplied `retry_after`.
- **Prevention**: `AGENTS.md` permanent rules + regression suites
  (`test_documents.py`, frontend upload/error/attach tests).

## Verification (quota-conscious)

- Real `c2 - NoSQL.pdf` in Chrome with the worker stopped: extracted
  17,173 chars / 48 pages, queued for analysis, **zero** provider calls;
  test course deleted afterwards. DOCX upload, corrupt/unsupported/
  oversized inline errors (French), Google-not-configured error, and a
  tutor attachment answered from its own content (1 provider call total).
- Automated: backend 208 tests, frontend 50 tests, production build —
  counts in the implementation report.
