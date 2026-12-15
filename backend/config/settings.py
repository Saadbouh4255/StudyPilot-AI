import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "development-only-change-before-deployment")
DEBUG = os.getenv("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = [h.strip() for h in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h.strip()]
# Render injects the public hostname; trust it without manual host config.
_render_host = os.getenv("RENDER_EXTERNAL_HOSTNAME", "")
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)
    ALLOWED_HOSTS.append(".onrender.com")
INSTALLED_APPS = ["django.contrib.contenttypes", "django.contrib.auth", "django.contrib.sessions",
                  "django.contrib.staticfiles", "studyai"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # WhiteNoise serves collected static files in production (gunicorn
    # has no static handler); harmless locally when installed.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
def parse_database_url(url):
    """DATABASE_URL -> Django DB dict (production Postgres/Supabase).

    Stdlib-only parsing so local SQLite development needs no extra
    dependency handling; psycopg2 is only imported by Django when the
    Postgres engine is actually selected.
    """
    from urllib.parse import parse_qs, unquote, urlparse

    parsed = urlparse(url)
    if parsed.scheme not in ("postgres", "postgresql"):
        raise ValueError("DATABASE_URL must use postgres:// or postgresql://")
    query = parse_qs(parsed.query)
    name = parsed.path.lstrip("/") or "postgres"
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(name),
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname or "",
        "PORT": str(parsed.port or 5432),
        "CONN_MAX_AGE": 600,
        "OPTIONS": {"sslmode": query.get("sslmode", ["require"])[0]},
    }


# Postgres is opt-in so local development/tests keep SQLite even when
# DATABASE_URL is present in backend/.env (used for prod injection).
if os.getenv("DATABASE_URL") and os.getenv("DJANGO_USE_POSTGRES", "false").lower() == "true":
    DATABASES = {"default": parse_database_url(os.environ["DATABASE_URL"])}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3",
                             "OPTIONS": {"timeout": 20}}}
# Supabase Storage for queued upload files (private bucket). Unset
# locally -> uploads stay on the local filesystem (UPLOAD_DIR).
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "course-uploads")
# Remote storage only in the Postgres (production) environment, so a
# local dev server sharing backend/.env can never write prod buckets.
SUPABASE_STORAGE_ENABLED = bool(
    SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY
    and os.getenv("DJANGO_USE_POSTGRES", "false").lower() == "true")
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")  # legacy shared key; feature services never fall back to it
# Multi-provider keys (backend-only; never exposed to the frontend).
# Empty = that provider is skipped by the router and Groq-only routing applies.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "") or os.getenv("GOOGLE_API_KEY", "")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
GEMINI_BASE_URL = os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
# Free-tier model chains per provider (comma-separated overrides).
# Defaults verified against provider docs/catalogues Dec 2026; only
# models confirmed free-tier eligible / zero-price :free are listed.
GEMINI_MODELS = [m.strip() for m in os.getenv(
    "GEMINI_MODELS", "gemini-3.5-flash-lite,gemini-3.8-flash").split(",") if m.strip()]
OPENROUTER_MODELS = [m.strip() for m in os.getenv(
    "OPENROUTER_MODELS",
    "z-ai/glm-5.3:free,google/gemma-4-31b-it:free,google/gemma-4-26b-a4b-it:free",
).split(",") if m.strip()]
# Dedicated Groq key per AI functionality (feature/task kind -> env value).
# Each feature exclusively uses its own key; empty means that feature is unavailable.
GROQ_FEATURE_KEYS = {
    "analysis": os.getenv("GROQ_API_KEY_COURSE_ANALYSIS", ""),
    "quiz": os.getenv("GROQ_API_KEY_QUIZ_GENERATION", ""),
    "corrective_practice": os.getenv("GROQ_API_KEY_CORRECTIVE_PRACTICE", ""),
    "tutor": os.getenv("GROQ_API_KEY_AI_TUTOR", ""),
    "knowledge_dna": os.getenv("GROQ_API_KEY_KNOWLEDGE_DNA", ""),
    "mistake_diagnosis": os.getenv("GROQ_API_KEY_MISTAKE_DETECTIVE", ""),
    "teach_back": os.getenv("GROQ_API_KEY_TEACH_BACK", ""),
    "exam_rescue": os.getenv("GROQ_API_KEY_EXAM_RESCUE", ""),
    "study_plan": os.getenv("GROQ_API_KEY_STUDY_PLAN", ""),
    "recommendations": os.getenv("GROQ_API_KEY_RECOMMENDATIONS", ""),
    "explanation": os.getenv("GROQ_API_KEY_QUIZ_EXPLANATION", ""),
    "weaknesses": os.getenv("GROQ_API_KEY_WEAKNESSES", ""),
    "follow_ups": os.getenv("GROQ_API_KEY_FOLLOW_UPS", ""),
    "offline_study_pack": os.getenv("GROQ_API_KEY_OFFLINE_STUDY_PACK", ""),
}
# Max concurrent provider requests per feature (independent queues per feature).
GROQ_FEATURE_CONCURRENCY = max(1, int(os.getenv("GROQ_FEATURE_CONCURRENCY", "2")))
GROQ_MODEL = os.getenv("GROQ_MODEL", "")
# Optional per-feature model override (empty = shared GROQ_MODEL above).
# Keys above remain exclusive per feature; only the model may fall back.
GROQ_FEATURE_MODELS = {
    "analysis": os.getenv("GROQ_MODEL_COURSE_ANALYSIS", ""),
    "quiz": os.getenv("GROQ_MODEL_QUIZ_GENERATION", ""),
    "corrective_practice": os.getenv("GROQ_MODEL_CORRECTIVE_PRACTICE", ""),
    "tutor": os.getenv("GROQ_MODEL_AI_TUTOR", ""),
    "knowledge_dna": os.getenv("GROQ_MODEL_KNOWLEDGE_DNA", ""),
    "mistake_diagnosis": os.getenv("GROQ_MODEL_MISTAKE_DETECTIVE", ""),
    "teach_back": os.getenv("GROQ_MODEL_TEACH_BACK", ""),
    "exam_rescue": os.getenv("GROQ_MODEL_EXAM_RESCUE", ""),
    "study_plan": os.getenv("GROQ_MODEL_STUDY_PLAN", ""),
    "recommendations": os.getenv("GROQ_MODEL_RECOMMENDATIONS", ""),
    "explanation": os.getenv("GROQ_MODEL_QUIZ_EXPLANATION", ""),
    "weaknesses": os.getenv("GROQ_MODEL_WEAKNESSES", ""),
    "follow_ups": os.getenv("GROQ_MODEL_FOLLOW_UPS", ""),
    "offline_study_pack": os.getenv("GROQ_MODEL_OFFLINE_STUDY_PACK", ""),
}
# Optional per-feature fallback model chain (comma-separated env vars;
# empty = quality-compatible defaults by primary model in groq.py).
GROQ_FEATURE_FALLBACK_MODELS = {
    feature: [m.strip() for m in os.getenv(f"GROQ_FALLBACK_MODEL_{suffix}", "").split(",") if m.strip()]
    for feature, suffix in [
        ("analysis", "COURSE_ANALYSIS"), ("quiz", "QUIZ_GENERATION"),
        ("corrective_practice", "CORRECTIVE_PRACTICE"), ("tutor", "AI_TUTOR"),
        ("knowledge_dna", "KNOWLEDGE_DNA"), ("mistake_diagnosis", "MISTAKE_DETECTIVE"),
        ("teach_back", "TEACH_BACK"), ("exam_rescue", "EXAM_RESCUE"),
        ("study_plan", "STUDY_PLAN"), ("recommendations", "RECOMMENDATIONS"),
        ("explanation", "QUIZ_EXPLANATION"), ("weaknesses", "WEAKNESSES"),
        ("follow_ups", "FOLLOW_UPS"), ("offline_study_pack", "OFFLINE_STUDY_PACK"),
    ]
}
# Central quota scheduler: tokens kept in reserve for interactive features,
# how long a background request may wait inline before deferring to its
# worker's pause/resume cycle, and the anti-starvation limit.
AI_INTERACTIVE_TOKEN_RESERVE = max(0, int(os.getenv("AI_INTERACTIVE_TOKEN_RESERVE", "2500")))
AI_SCHEDULER_WAIT_SECONDS = max(0, int(os.getenv("AI_SCHEDULER_WAIT_SECONDS", "90")))
AI_QUEUE_MAX_WAIT_SECONDS = max(0, int(os.getenv("AI_QUEUE_MAX_WAIT_SECONDS", "90")))
AI_BACKGROUND_MAX_WAIT_SECONDS = max(0, int(os.getenv("AI_BACKGROUND_MAX_WAIT_SECONDS", "600")))
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in os.getenv(
    "DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174"
).split(",") if origin.strip()]
# Local OCR for scanned/image PDFs (free, on-device). Empty = auto-detect
# "tesseract" on PATH. TESSDATA_PREFIX/LD_LIBRARY_PATH are inherited from the
# process environment when a non-system Tesseract copy is used.
TESSERACT_CMD = os.getenv("TESSERACT_CMD", "")
# Uploaded PDFs awaiting background extraction (OCR pipeline).
UPLOAD_DIR = os.getenv("UPLOAD_DIR", str(BASE_DIR / "uploads"))
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Production hardening (kept safe for local development by default).
SESSION_COOKIE_SECURE = os.getenv("DJANGO_SESSION_COOKIE_SECURE", "false").lower() == "true"
CSRF_COOKIE_SECURE = os.getenv("DJANGO_CSRF_COOKIE_SECURE", "false").lower() == "true"
SECURE_SSL_REDIRECT = os.getenv("DJANGO_SECURE_SSL_REDIRECT", "false").lower() == "true"
SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_SECURE_HSTS_SECONDS", "0" if DEBUG else "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = os.getenv("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", "false").lower() == "true"
SECURE_HSTS_PRELOAD = os.getenv("DJANGO_SECURE_HSTS_PRELOAD", "false").lower() == "true"
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
CSRF_COOKIE_SAMESITE = os.getenv("DJANGO_CSRF_COOKIE_SAMESITE", "Lax")
SESSION_COOKIE_SAMESITE = os.getenv("DJANGO_SESSION_COOKIE_SAMESITE", "Lax")
SECURE_REFERRER_POLICY = os.getenv("DJANGO_SECURE_REFERRER_POLICY", "same-origin")
# Behind Render's TLS terminator (production only, env-gated).
if os.getenv("DJANGO_BEHIND_PROXY", "false").lower() == "true":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    USE_X_FORWARDED_HOST = True
