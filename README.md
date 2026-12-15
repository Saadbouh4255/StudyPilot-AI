# StudyPilot AI

Learn with direction. StudyPilot AI turns your own course documents into an
interactive study system: upload a course, and the app analyzes it into
concepts you can quiz yourself on, explore as a knowledge graph, discuss
with a grounded AI tutor, and review through personalized study plans and
offline packs — in English, French, or Arabic (with full RTL support).

**Live application:** https://studypilot-ai-dusky-chi.vercel.app/

## The problem

Students accumulate course PDFs, slides, and notes, but studying from static
files is passive: re-reading highlights little, self-testing is tedious to
prepare, and generic AI chatbots answer without grounding in the actual
course material (and sometimes invent details).

## The solution

StudyPilot AI closes the loop between documents and understanding:

- **Course ingestion & analysis** — upload PDF, DOCX, PPTX, XLSX, TXT,
  Markdown, or images (OCR included, Tesseract preferred with a RapidOCR
  fallback). Documents are extracted page/slide/sheet by page, analyzed into
  summaries, key definitions, and revision notes, with verbatim source
  quotes that later ground every generated artifact.
- **AI Tutor** — streaming chat over your whole course library with
  citations (page/slide/row), answering in the language of your question.
  Pure greetings get an instant conversational reply; course questions are
  answered from retrieved passages with sources.
- **Knowledge DNA** — an interactive concept graph (packages per course)
  showing how ideas connect, with search, zoom/pan, and concept details.
- **Quizzes & mistake analysis** — generated quizzes with grounded
  questions, corrective practice, and a "Mistake Detective" that diagnoses
  why an answer was wrong and builds targeted follow-up exercises.
- **Teach Back AI** — explain a concept in your own words and receive
  grounded feedback plus a follow-up question, with a short verification
  quiz recorded as learning evidence.
- **Study Plan & Exam Rescue** — a personalized plan built from your
  progress, weak topics, and available daily time.
- **Progress & motivation** — XP, levels, streaks, and quiz accuracy.
- **Export Center & Offline Pack** — PDF reports and encrypted offline
  study packs (PWA) so you can keep studying without a connection.
- **Light & dark themes**, fully localized interface (EN/FR/AR) with RTL.

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | React 19 + Vite, plain CSS design tokens, KaTeX for math |
| Backend | Django 5.2 (Python 3.12), Gunicorn |
| AI providers | Groq (primary), Google Gemini, OpenRouter (free tiers, routed with failover and quota-aware scheduling) |
| Database | PostgreSQL in production (Supabase); SQLite for local development |
| Storage | Supabase Storage (private bucket) in production |
| Document processing | pypdf plus standard-library OOXML parsing, Tesseract / RapidOCR |

All AI generation goes through a multi-provider router with per-feature
order, model-level fallbacks, a shared quota scheduler backed by the
database, and strict output validation (every generated claim must cite a
real passage; invalid output is regenerated or dropped per item, never
invented).

## Architecture overview

```
Browser (React SPA)
  │  /api/* (same-origin; Vercel rewrites to Render in production)
  ▼
Django API ──► PostgreSQL (courses, users, conversations, quota state)
  │   │
  │   └────► Supabase Storage (uploaded course files)
  ├────► Background worker (process_ai_jobs): analysis, quizzes, OCR
  └────► Provider router ──► Groq / Gemini / OpenRouter (free tiers)
```

- The frontend never calls AI providers directly; the backend enforces
  grounded, cited generation and returns stable, localized error codes.
- Long jobs (course analysis, quiz generation) run in the background
  worker with resumable, page-level checkpoints; the UI polls status.
- `GET /api/health/` is a dependency-free readiness endpoint used by the
  frontend's cold-start probe and external uptime monitoring.

## Local development

Prerequisites: Python 3.12+, Node.js 20+. Optional (documented in
`backend/.env.example`): Groq/Gemini/OpenRouter keys, Tesseract for
scanned-PDF OCR. Without any API keys the app starts in demonstration mode.

From the repository root, `./start.sh` installs missing dependencies
(virtualenv in `backend/.venv`, `npm ci` in `frontend/`) and starts the
worker, Django on port 8000, and Vite on port 5173.

Manual equivalent:

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # then fill in your own keys (never commit .env)
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver          # terminal 1
.venv/bin/python manage.py process_ai_jobs    # terminal 2

cd frontend && npm ci && npm run dev          # terminal 3
```

Open http://127.0.0.1:5173/ and create an account.

### Environment variables

Copy `backend/.env.example` to `backend/.env` and replace every placeholder.
The essential ones:

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Django secret key (required in production) |
| `DJANGO_DEBUG` | `false` in production |
| `DATABASE_URL` | PostgreSQL URL in production; leave unset for local SQLite |
| `GROQ_API_KEY` | Groq API key (primary AI provider) |
| `GEMINI_API_KEY` | Google AI Studio key (fallback provider) |
| `OPENROUTER_API_KEY` | OpenRouter key (fallback provider) |

Optional per-feature overrides follow the pattern
`GROQ_API_KEY_<FEATURE>` / `GROQ_MODEL_<FEATURE>` (e.g.
`GROQ_API_KEY_QUIZ_GENERATION`); see `backend/.env.example` for the full
list, model choices, and Google Drive / Supabase storage options. Never
commit real keys: `.env` files are git-ignored.

## Testing

```bash
# Backend (mocked providers — no real AI calls)
cd backend && .venv/bin/python manage.py test studyai.tests

# Frontend
cd frontend && npm test -- --run && npm run build
```

## Deployment

`main` is the single source of truth and the only branch.

- **Frontend** — Vercel project rooted at `frontend/`
  (Production Branch: `main`, auto-deploys on push).
- **Backend** — Render web service (root directory `backend/`, deployment
  branch `main`, auto-deploy on push) running Gunicorn plus the
  `process_ai_jobs` worker under a supervisor loop.
- **Data** — Supabase PostgreSQL + private Storage bucket; credentials are
  supplied through each platform's environment settings only.

Render's free tier sleeps after ~15 minutes without traffic; an external
uptime monitor pings `GET /api/health/` every 5 minutes to keep the
service warm, and the frontend shows a localized "Connecting…" state with
bounded retries if it ever cold-starts.

## License

MIT — see [LICENSE](LICENSE).
