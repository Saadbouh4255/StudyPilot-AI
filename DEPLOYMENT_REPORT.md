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
