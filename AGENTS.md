# StudyPilot AI — permanent development rules

These rules exist because previously fixed defects regressed after unrelated
changes. Read them before editing backend or frontend code.

## Branch & deployment policy (single source of truth)

`main` is the ONLY branch. Vercel (Production Branch = `main`) and Render
(Deployment Branch = `main`, autoDeploy) both deploy automatically from
`main`. Commit and push fixes directly on `main` — do not create feature
branches, bisect branches, or long-lived side branches. (Temporary
preview branches used for iPhone bisect testing must be deleted right
after use; the repo must always end with `main` only, locally and
remotely.)

## Verification discipline

- Run the **full** backend suite (`backend: .venv/bin/python manage.py test studyai.tests`)
  and frontend suite (`frontend: npm test -- --run`) plus `npm run build`
  before committing. Report the exact counts from the run; never claim a
  suite passed from memory.
- Tests must never call the real Groq API: mock `run_task` / `get_service`.
  Live Chrome verification must be quota-conscious: stop the worker
  (`process_ai_jobs`) while testing uploads so analysis cannot burn quota,
  count every provider call actually made, and report the count.
- Delete any test courses/attachments created during live verification
  (by id/title from that session only) and remove temporary test files
  from the repo tree before committing. Never delete pre-existing user data.
- Back up `backend/db.sqlite3` to `/tmp/opencode/` before applying migrations.
- `.env` hygiene: exactly one assignment per key; NEVER paste chat/prompt
  text into `backend/.env` (observed 2026-12-14: a paste overwrote the
  OpenRouter key line and appended ~300 lines of prose). After editing
  keys, verify only lengths/formats (never print values) and check for
  duplicate assignments. The router ignores malformed provider keys
  (`providers._key_looks_valid`) with a server-log warning — if a provider
  suddenly disappears from routing, check `.env` integrity first.
- Async status polling must include EVERY non-terminal backend status
  (for course analysis: `queued`, `extracting`, `processing`). Omitting
  `extracting` froze the UI at the extraction percentage forever while
  the backend completed (2026-12-14 live repro on two accounts). When a
  new backend job state is added, audit every frontend poll guard.
- Quiz jobs run at interactive priority (`get_service("quiz",
  priority=0)` for every batch): jobs are always user-waiting (the UI
  polls them), so the scheduler reserve must not defer questions behind
  bucket refills (measured: first questions at 5.5–9.9 s and full quiz
  in seconds after, vs 28–90 s reserve waits per batch before).
  Provider-side 429s still fall through the chain instantly.
- Provider fail-fast: only the LAST model in a chain may sleep-retry a
  429 in-request (`sleep_on_429`); earlier models fail fast to the next
  model/provider. A 6h-class cooldown must never surface as the user
  message when a genuine shorter retry exists (`_pick_error`).

## Process discipline

- After backend code changes, restart **exactly one** `runserver` and **one**
  `process_ai_jobs`; verify the listening pid on port 8000. A stale server
  serving old code is a recurring source of false failures (e.g. 404 on new
  endpoints). Confirm with `ps` + `ss -ltnp`, not by assumption.

## Error contract (user-facing errors)

- Backend returns stable machine codes (`studyai/document_extraction.py`,
  errors envelope `{"error": {"code", "message", "details?", "kind?",
  "retry_after?"}}`). The frontend localizes **by code**
  (`localizedError()` in `frontend/src/App.jsx`, copy in en/fr/ar in `STR`).
- Never expose provider names, model names, API/token details, HTTP codes,
  URLs or raw exception text to students. Technical detail goes to server
  logs only (`logging.exception`). `studentText()` is the last-resort
  sanitizer for legacy string messages — keep its technical filters intact.
- Messages must say what went wrong, where (name the file/field/action),
  and how to recover (retry, replace, remove, split, unlock, re-export).
  Limits shown to students come from server `details`
  (`MAX_FILE_BYTES`, `MAX_EXTRACTED_CHARS`, `MAX_UNITS` in
  `document_extraction.py`) — the single source of truth; the frontend
  constants (`MAX_COURSE_FILE_BYTES`, `ACCEPTED_EXTS`) must match.
- Duplicate the same information once: inline field/panel errors for upload
  problems (`upload-error` in the upload panel), global `Notice` inside the
  top of `<main>` for everything else. No bottom-screen toasts.
- Temporary quota waits auto-resume (frontend retry budget ~240 s); only
  show a recovery time when the provider supplied a reliable `retry_after`.
  Never invent times. Daily-limit wording only for `quota_exceeded` /
  `kind="daily"`.

## Document pipeline invariants

- Format detection is by **magic bytes first**, extension second
  (`document_extraction.detect_format`). Never trust the filename alone.
- Extracted units (PDF pages, slides, sheets, heading sections) are joined
  with form-feed `\f`, never `\n` — citation page/slide/sheet numbers are
  derived by counting `\f` (`global_tutor._source_meta_full`). Joining with
  `\n` silently destroys all page citations.
- PDF digital-vs-scanned classification is **coverage-based**
  (`views._pdf_classification`): a few thin/title-only pages with images in
  an otherwise rich document (the `c2 - NoSQL.pdf` regression: 6 of 48
  pages <40 chars) must never be *rejected* as "scanned" — they route to
  the background OCR path when an engine exists (so diagram/screenshot
  content is not silently ignored) and downgrade to the digital path
  when none does. Scanned-like means most pages thin/empty. Empty-page
  markers (`[Page N ...]`) measure as zero length in classification.
- The 1,000,000-char extracted-text cap applies on **every** path
  (sync, async, worker) — check new branches against it.
- Every `Course.objects.create` path must set `source_format`
  (sync create, async `_execute` create, background stored-file create).
  A missed path once labelled long DOCX courses as `pdf` (caught live).
- OCR engines are optional at runtime: system Tesseract preferred,
  RapidOCR (`rapidocr-onnxruntime`) fallback. The analyze() probe stays
  OCR-free (`allow_rapidocr=False`); only the worker passes
  `allow_rapidocr=True`. `ocr_langs=None` must keep meaning "no OCR pass"
  (see `test_no_ocr_languages_skips_ocr_entirely`).
- Encryption check uses `is True` identity, not truthiness — mocked
  readers in tests expose truthy mock attributes.

## Regression tests that must stay green

- `test_documents.py`: all format extractors, detection error codes,
  PDF classification cases, upload endpoint contract, tutor attachments,
  Google import (mocked downloader + not-configured path), source metadata.
- `test_ocr.py`: OCR fallback/marker behavior and probe-skips-OCR.
- Frontend upload/error tests in `App.features.test.jsx`: accept list,
  oversized/unsupported inline errors, failed-upload input preservation,
  coded errors localized inside `<main>`, tutor attach lifecycle,
  slide/row source labels.

## Citations and honesty

- Never fabricate a `source_quote`, page, slide or row. Page/unit numbers
  are reported only when stored text actually contains `\f` separators.
- Previously uploaded courses keep their old stored content; new page
  citations apply to documents uploaded after the `\f` change.
- In reports, distinguish what was verified live (Chrome/DB/server log)
  from what is covered only by automated tests or code inspection, and
  state the actual number of provider calls made.


## Quiz generation invariants

- Batch validation is tolerant per question: invalid/ungrounded items are
  dropped and only the missing count is regenerated; a batch fails only
  when zero valid questions remain. Never reintroduce all-or-nothing
  batch validation.
- Batch sizing must fit the per-minute token bucket: cap 10 (6 for small
  contexts), one course section per batch, output-capacity bound for
  small models. A whole-course single request was measured to degrade
  into deferral chains (input estimate alone exceeds the bucket).
- Worker adaptive sizing (`_quiz_est_tokens`) must mirror the scheduler
  gate estimate (2.5 chars/token + fixed overhead + capped output +
  reserve). If the two diverge, batches defer until starvation.
- Invalid/ungrounded/JSON batch failures refill from saved questions
  (bounded attempts, reset on progress); they must not fail the job.
- 60-second rule: Smart finalizes automatically with whatever validated
  questions exist and never shows the internal target count; Manual
  shows real progress and at 60 s offers start-with-available
  (`finalize` endpoint, idempotent, 409 when empty) or continue waiting.
  The worker must exit on status `ready` without regenerating.

## Zero Regression Policy (mandatory)

- Fixing or adding one feature must never come at the expense of another
  working feature. Regression prevention is mandatory, not optional.
- Before making changes, identify all existing features that could be
  affected, and prefer the smallest change that fixes the problem
  (do not modify unrelated components unnecessarily).
- Preserve existing functionality, behavior, design, performance,
  security, and student data.
- After every significant modification, re-verify previously working
  features: run the complete backend and frontend suites, and verify the
  affected features through real end-to-end testing, not only mocked tests.
- Add regression tests for every fixed bug before considering it closed.
- If a modification breaks another feature, fix or revert the responsible
  change before proceeding; never leave a known-broken suite behind.
- The task is not complete until existing and newly implemented features
  have both been verified. Report only verified results and name every
  remaining limitation explicitly.

## OCR memory invariants (2026-12-14 production OOM incident)

- RapidOCR peaks at ~425-533 MB RSS per engine instance (measured);
  4 concurrent in-process engines = 1.38 GB. On Render Free (512 MiB,
  web+worker in one container) that OOM-killed the container in a loop:
  extraction restarted from page 0 (85% -> 0%) with edge 502s, confirmed
  by Render event `oomKilled: 512Mi`.
- RapidOCR therefore ALWAYS runs serialized (1 worker) in an isolated
  child process (`studyai/ocr_subprocess.py`, threads pinned to 1,
  image downscaled to 1600px). A killed child fails only that page
  (explicit unreadable marker); it must never take the container down.
  Tesseract (preferred when present, subprocess per page) may run with
  up to OCR_MAX_WORKERS (default 2) threads.
- Production installs tesseract-ocr (fra/eng/ara) + poppler-utils in
  the Render build by `apt-get download` + `dpkg-deb -x` into
  `./.sysroot` (Render build fs is read-only for apt state/locks, so
  `apt-get install` fails); the start command exports
  TESSERACT_CMD/TESSDATA_PREFIX/LD_LIBRARY_PATH/PATH from there when
  present. The RapidOCR child sets `oom_score_adj=1000` (sacrificial).
- Extraction checkpoints per page into `Course.extraction_parts`
  (migration 0021) via `on_page`; `_extract_pdf_sections(completed=...)`
  resumes finished pages (incl. OCR results) after any restart.
  Extraction resume attempts are bounded (analysis_retry_count, cap 5)
  then fail with `unreadable_document` + actionable message.
- The Render start command supervises `process_ai_jobs` in a restart
  loop (5s throttle) and gunicorn uses --timeout 600. Never run
  in-process parallel RapidOCR again.
