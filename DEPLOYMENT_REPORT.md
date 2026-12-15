# StudyPilot AI — Production Deployment Report

Date: 2026-12-14 (Europe/Paris)
Approved production branch: `ui/ux-premium-polish` (not merged to `main`)

## Public URLs

| Service | URL / reference |
|---|---|
| Application (Vercel, Hobby/free) | https://studypilot-ai-dusky-chi.vercel.app/ |
| Backend API (Render, Free web service) | https://studypilot-api-mc6v.onrender.com |
| GitHub repository | https://github.com/Saadbouh4255/StudyPilot-AI (branch `ui/ux-premium-polish`) |
| Supabase project | `StudyPilot-AI`, ref `vpgzjmlrtfqktuvjcakj`, region eu-west-1 |
| Supabase storage bucket | `course-uploads` (private) |

All selected services are free tiers (Vercel Hobby, Render Free, Supabase
Free). No credit card was used and no paid plan was enabled.

## Architecture (unchanged application stack)

- Frontend: React + Vite built and served by Vercel. `frontend/vercel.json`
  rewrites `/api/*` to the Render backend (Vercel serves the SPA, the browser
  only ever talks to same-origin `/api`).
- Backend: Django 5.2 + gunicorn (1 worker, 4 threads) on Render Free.
  The start command also launches `process_ai_jobs` in the same container,
  so queued course analyses and quiz jobs are processed without a second
  paid service. On startup the worker re-queues any `processing` job, so
  unfinished jobs resume after restarts/sleep.
- Database: Supabase PostgreSQL (via pooler, SSL required). Selected only
  when `DJANGO_USE_POSTGRES=true`; local development/tests keep SQLite.
- Files: queued PDF/image uploads are stored in the private Supabase
  Storage bucket (`backend/studyai/source_storage.py`) so they survive
  Render restarts. Tutor attachments store extracted text in PostgreSQL.
  Remote storage is additionally gated by `DJANGO_USE_POSTGRES` so a local
  server sharing `backend/.env` can never write to the production bucket.
- AI providers: unchanged multi-provider routing (Groq per-feature keys,
  Gemini, OpenRouter free models), all keys backend-only environment
  variables on Render. No key value is committed or printed anywhere.

## Clean production database policy (verified)

- Production PostgreSQL was created empty and populated **only** with
  Django schema migrations (36 public tables). No local SQLite record,
  account, course, document, quiz, conversation, statistic or AI content
  was uploaded, copied or migrated. The local SQLite database and files
  were left untouched and remain independent.
- `backend/db.sqlite3`, `backend/.env` and `backend/uploads/` are excluded
  from Git.
- Final verification after testing (below) showed `auth_user = 0`,
  `studyai_course = 0`, `studyai_quiz = 0`, `studyai_quizgenerationjob = 0`,
  `studyai_tutormessage = 0`, `studyai_tutorattachment = 0`,
  `django_session = 0`; storage bucket object count = 0.
- New students register normally (verified live, see below) and the
  temporary verification account was deleted with all of its data.
- Note recorded honestly: after that zero check, the account `saadbouh`
  (the project owner, registered 2026-12-14 20:08 UTC, 1 course uploaded)
  appeared in production through normal use of the public URL. It is the
  owner's own account, not verification data, and was preserved.

## Automatic deployment

- Render: service `studypilot-api` (`srv-dcg47mt6e07s73d14fj0`) is connected
  to GitHub branch `ui/ux-premium-polish` with `autoDeploy: yes`. Evidence:
  a normal `git push` created deploy `dep-dcg4bcvb9u1s73etrk00`
  (trigger `new_commit`, commit `5ca99ff`) with no manual action.
- Vercel: project `studypilot-ai` (`prj_XaZY4ApEYbAO22wf6GjMctpvip6b`) is
  Git-connected with deployments enabled; every push to
  `ui/ux-premium-polish` creates a deployment automatically (verified for
  commits `5ca99ff`, `15a1be8`, `4938484`). The production domain
  `studypilot-ai-dusky-chi.vercel.app` is assigned to git branch
  `ui/ux-premium-polish` (documented Vercel domain-to-branch assignment),
  so each pushed commit updates the public URL automatically. Vercel's
  `productionBranch` itself remains `main` (it is not settable via the
  public API — confirmed in the OpenAPI spec) and `main` is intentionally
  untouched until the owner approves a merge.

## Production verification actually performed (real Chrome, 2026-12-14)

Using a temporary account (`prod_e2e_2026`, deleted afterwards) on the
public Vercel URL:

1. Registration through the real UI (including the password-strength
   rejection path), 4-step onboarding, dashboard reached.
2. TXT upload → the restored analysis loading interface appeared
   immediately (three animated dots, localized status, indeterminate bar,
   disabled submit), then the completed course opened automatically with a
   grounded summary and verbatim source quote. No refresh needed.
3. Smart Quiz auto-generated 10 grounded questions (completed well within
   the 60 s rule, no count prompt shown), answers submitted, server-side
   grading recorded (3/10 with per-question explanations).
4. Mistake Detective listed the saved mistakes with targeted review from
   saved explanations, and one live diagnosis returned a grounded
   hypothesis with a verbatim course quote.
5. AI Tutor (streaming) answered a course question with a
   course/section citation disclosure.
6. Knowledge DNA generated a concept graph with grounded definitions,
   verbatim quotes and mastery state from recorded evidence.
7. Persistence: full page reload kept the session, course and FR language.
   Language switch to French verified; mobile viewport (390×844) rendered
   the responsive layout; final page load had zero console errors.

Provider usage for this verification: **5 feature-level AI tasks**
(1 course analysis, 1 smart-quiz generation job, 1 tutor answer,
1 mistake diagnosis, 1 knowledge-DNA generation). No other live provider
calls were made during deployment verification.

## Performance / limits observed

- Warm backend: `GET /api/status/` ≈ 0.34 s; Vercel page ≈ 0.7 s.
- Render Free sleeps after inactivity; the first request after sleep can
  take roughly a minute (normal Render free behaviour, accepted). Cold
  start was not measured live this session — stated honestly rather than
  estimated.
- The whole E2E (web + worker in one 512 MB free container, including
  pypdf extraction) ran without crashes or OOM. `rapidocr-onnxruntime`
  (with opencv/onnxruntime) is installed; scanned-PDF OCR live on Render
  was not exercised this session (no Tesseract on Render; RapidOCR is the
  worker fallback).
- Teach Back, Exam Rescue, Study Plan and Offline Study Pack were not
  exercised live (quota conservation); they are covered by the automated
  suites below with mocked providers.
- POST requests through Vercel reach Django via a 308 trailing-slash
  redirect to slashless routes (both forms are routed by
  `backend/config/urls.py`, covered by `test_production.py`). Verified
  working in Chrome (registration, uploads, quiz submit).

## Test suites (final code, run 2026-12-14)

- Backend: `backend: .venv/bin/python manage.py test studyai.tests`
  → **282/282 passed** (includes 5 new production-config regression tests
  in `studyai/tests/test_production.py`: DATABASE_URL parsing,
  local/Supabase storage roundtrip with mocked HTTP, slashless routes).
- Frontend: `frontend: npm test -- --run` → **63/63 passed**;
  `npm run build` → OK.

## Supabase housekeeping performed with explicit authorization

- Verified `Balagh-MRU-2026` (`kvhggkrnlxghstlzgcde`) before deletion and
  backed up its database schema/data dumps and all stored files
  (60 files) to `/tmp/opencode/` (`balagh_backup.sql`, `balagh_data.sql`,
  `balagh_files/`) before deleting only that project.
- `Sammoug_projet` (`mskujfduemrwxkvkqcbs`) was not modified.
- Created the new free project `StudyPilot-AI` above.

## Configuration summary (names only, no values)

Render environment: `DJANGO_SECRET_KEY`, `DATABASE_URL`,
`DJANGO_USE_POSTGRES=true`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`,
`SUPABASE_STORAGE_BUCKET`, `DJANGO_ALLOWED_HOSTS`,
`DJANGO_CSRF_TRUSTED_ORIGINS`, `PYTHON_VERSION=3.12.7`, plus all existing
provider keys (`GROQ_API_KEY_*` per feature, `GEMINI_API_KEY`,
`OPENROUTER_API_KEY`, model overrides). Local `backend/.env` was verified
to contain exactly one assignment per key after editing.

---

# Incident 2026-12-14 — analysis loop 85% -> 0%, HTTP 502 (fixed)

## Symptoms (owner report, production)

Course `c2` (`504d53a8-cd22-4f9a-a952-c5cf8d257d6c`, account `saadbouh`)
stuck at 85% ("Préparation de vos supports de révision..."), then progress
returned to 0% and restarted. Chrome showed repeated 502s on
`GET /api/courses/{id}/status` and a 403 on `/api/auth/register`.

## Root cause (evidenced, not assumed)

1. **Container OOM loop — the 85% -> 0% reset.** Render service events show
   repeated `server_failed` with `reason.oomKilled {memoryLimit: 512Mi}`
   (20:10:28, 20:11:42, 20:13:16, 20:15:08, 20:17:05, 20:19:49 UTC, and
   again after the first fix attempt at 20:26-20:29). Container start
   lines in app logs recur every ~90 s. The worker OCR phase ran 4 threads,
   each constructing a fresh in-process RapidOCR engine. Measured locally
   on this exact file: one RapidOCR call peaks at **533 MB RSS**, four
   concurrent engines at **1.38 GB** — alone exceeding the 512 MiB free
   container shared with gunicorn + worker. Each OOM restart re-ran
   extraction from page 0 (41/48 digital pages re-done, then death in the
   OCR phase), which is exactly the displayed 85% -> 0% loop. The analysis
   stage (AI) was never reached during the loop, so no provider quota was
   burned by it; completed AI sections were never repeated because none
   had been produced yet.
2. **HTTP 502s** were generated by Render's edge while the container was
   down/restarting (gunicorn boot alone takes ~15 s). Whenever the
   container was up, `/api/courses/{id}/status` returned 200 in app logs;
   direct and Vercel-proxied responses were identical in those windows.
   The status endpoint itself was healthy — it was unavailable only
   because the process was dead. Frontend polling already retains the
   last displayed progress on fetch errors and never starts a new
   analysis; the reset came from the backend restarting extraction.
3. **HTTP 403 on register**: logs show two `POST /api/auth/register`
   0.23 s apart — first **201** (account created, 20:08:39Z), second
   **403 (1004 bytes)**. Cause: double submit. `login()` after the first
   success rotates the CSRF token, so the duplicate POST failed CSRF
   verification (Django 403). Not an origin/cookie configuration issue.

## Fixes (commits `1ba8d4a`, `4501065`, `ee27e53` on `ui/ux-premium-polish`)

- RapidOCR now runs **serialized (1 worker) in an isolated child process**
  (`studyai/ocr_subprocess.py`): thread counts pinned to 1, image
  downscaled to 1600 px, `oom_score_adj=1000` so the kernel kills the
  child — never the container — if memory spikes. A failed child fails
  only that page (explicit unreadable marker).
- Production OCR uses **Tesseract + poppler from a build-time sysroot**:
  Render's build filesystem is read-only for apt, so the build downloads
  the deb closure (`apt-get download`, no root/lock) and extracts it into
  `./.sysroot`; the start command exports
  `TESSERACT_CMD`/`TESSDATA_PREFIX` (auto-detected)/`LD_LIBRARY_PATH`/`PATH`
  from there when present. Tesseract runs as light subprocesses
  (default 2 workers).
- **Extraction checkpoints**: per-page results persist in PostgreSQL
  (`Course.extraction_parts`, migration 0021) as each page finishes;
  after any restart, extraction resumes from the checkpoint — finished
  pages, including OCR'd ones, are never redone and displayed progress
  stays monotonic.
- **Bounded attempts**: extraction resumes are counted
  (`analysis_retry_count`); after 5 resumes the course fails with a
  clear, actionable `unreadable_document` message instead of looping.
  Manual retry (owner UI button) resets the budget, as before.
- Worker supervision: the start command supervises `process_ai_jobs` in
  a 5 s-throttled restart loop; gunicorn timeout raised 300 s -> 600 s.
- Processing retries now use **exponential backoff** (30 s, 60 s, 120 s…
  capped 600 s) instead of linear delays.
- Auth form is single-flight (in-flight guard + disabled submit),
  eliminating the double-register/CSRF-403 race.
- Regression tests: `test_extraction_resume.py` (8 tests: child-process
  isolation + failure, serialization budget, checkpoint skip/checkpoint
  write, bounded attempts, exponential backoff) and a frontend
  double-submit test. Full suites: backend **290/290**, frontend
  **64/64**, production build OK.

## Recovery of course `c2` (no re-upload)

The 41 digital pages checkpointed during the incident were reused. The
resumed extraction finished the 7 screenshot pages via the sysroot
Tesseract, then analysis completed: **ready, 5/5 sections**.
Content: 19,763 chars, **0 unreadable-page markers**. Render events show
**no `oomKilled` after the fix** (last one 20:29:51Z, before `ee27e53`).

## Content quality (c2, checked against its own extracted text)

- Summary (French, section-structured) with verbatim source quote ✓
- 21 concepts, 17 revision notes, 17 key definitions — **55/55 source
  quotes verbatim** in the extracted course text, 0 ungrounded.
- Coverage follows the course arc (Big Data → MapReduce → NoSQL types →
  MongoDB model/BSON → tools → aggregation/sharding); OCR-recovered
  pages contain correct French slide text (Studio 3T, Compass,
  aggregation stages).

## Performance measured

- Warm `/api/status/`: ~0.32 s (direct and via Vercel).
- Local extraction of c2 (dedicated CPU): 4.3 s total (digital pass
  <0.5 s, 7 OCR pages the rest).
- Render (shared free CPU): digital checkpoint resume instant; OCR pages
  ~25-50 s each (102 s for the resumed remainder observed in DB polls:
  41->47 pages in ~3.5 min); analysis 5 sections completed within
  ~1 min of polling once extraction finished.
- Render cold start after sleep was not measured live this session
  (service stayed active); boot-to-Listening measured ~15 s in restart
  logs. Free-tier sleep remains an accepted limitation.
- Earlier verified timings still stand: Smart Quiz questions ready
  well under 60 s, tutor/DNA/detective seconds-scale on the small
  test course.

## Provider/API consumption this investigation

- Incident loop: **0 AI calls** (died in local OCR extraction).
- c2 completion after fix: **5 logical analysis tasks** (one per section,
  no retries — `analysis_retry_count` back to 0, all parts saved).
- No other live AI calls were made for diagnosis or testing (all failure
  simulations used mocks; OCR measurements were local CPU only).

## Feature verification matrix

Live-verified in production (real Chrome/API/DB): registration +
validation paths, session persistence, TXT upload/analysis, PDF
digital extraction, PDF OCR extraction (c2), analysis loading UI +
progress, summary/revision content (quality checks above), Smart Quiz,
AI Tutor streaming, Knowledge DNA, Mistake Detective, progress/XP,
FR UI, mobile viewport, reload persistence.
Automated-only (mocked providers, local suites): Teach Back, Exam
Rescue, Study Plan, Offline Study Pack sync, PDF exports, Arabic RTL
rendering, corrective-practice linking. These were not re-run live to
conserve free quota; no code path used by them changed except shared
retry backoff (covered by tests).

## Remaining limitations

- Render Free: 512 MiB RAM / shared CPU / sleep. RapidOCR cannot run
  successfully in-container (424 MB floor per engine); without the
  sysroot Tesseract those pages degrade to explicit markers (no loop).
- Vercel `productionBranch` remains `main` (API cannot set it); the
  production domain is pinned to `ui/ux-premium-polish` instead.
- One auto-deploy webhook was missed for `ee27e53`; the deploy was
  triggered via API and completed. Render `new_commit` auto-deploys
  otherwise verified repeatedly.
- Owner account `saadbouh` and course `c2` preserved intact (c2 now
  `ready`). `main` untouched. Local SQLite/storage independent.
