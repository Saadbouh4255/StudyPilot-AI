"""Run one worker per backend database to process long courses in the background."""

import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from studyai.course_processing import process_course, process_quiz_job
from studyai.models import Course, QuizGenerationJob


class Command(BaseCommand):
    help = "Process queued long-course analyses. Run alongside Django; jobs resume after restart."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Process one available job and exit.")

    def _quota_available(self, feature):
        """True when the shared scheduler shows the feature's primary model
        scope refilled enough for a typical request — lets jobs resume
        earlier than a conservative provider reset estimate."""
        from django.conf import settings

        from studyai.ai_scheduler import get_scheduler

        models = getattr(settings, "GROQ_FEATURE_MODELS", {}) or {}
        model = models.get(feature) or getattr(settings, "GROQ_MODEL", "")
        from studyai.groq import DEFAULT_FALLBACKS

        chain = [model] + [m for m in DEFAULT_FALLBACKS.get(model, []) if m and m != model]
        scheduler = get_scheduler()
        reserve = int(getattr(settings, "AI_INTERACTIVE_TOKEN_RESERVE", 2500) or 0)
        # A minimal adaptive batch (~1200 tokens over the reserve) can run
        # on ANY chain model; checking only the primary model starved jobs
        # while a fallback bucket sat full.
        for candidate in chain:
            try:
                scheduler._refill_db(candidate)
            except Exception:
                pass
            remaining = scheduler.snapshot(model=candidate).get("remaining_tokens")
            if remaining is None:
                # Unknown/expired snapshot: let the attempt proceed; the
                # scheduler gate and provider response will refresh state.
                return True
            if remaining >= reserve + 1200:
                return True
        return False

    def handle(self, *args, **options):
        # Only one worker should run against this SQLite database.
        Course.objects.filter(analysis_state__in=["processing", "extracting"]).update(analysis_state="queued")
        QuizGenerationJob.objects.filter(status="processing").update(status="queued")
        while True:
            candidate = Course.objects.filter(
                analysis_state="queued", analysis_retry_at__lte=timezone.now(),
            ).order_by("created_at").first()
            if candidate is None:
                # Only internal reserve deferrals may resume early. Provider
                # Retry-After can describe a different (e.g. daily) limit;
                # a healthy minute-bucket snapshot cannot override it.
                for waiting in Course.objects.filter(
                    analysis_state="queued",
                    analysis_error__startswith="Waiting for scheduler reserve",
                ).order_by("created_at")[:5]:
                    if self._quota_available("analysis"):
                        candidate = waiting
                        break
            if candidate:
                claimed = Course.objects.filter(pk=candidate.pk, analysis_state="queued").update(
                    analysis_state="processing", analysis_error="",
                )
                if claimed:
                    candidate.refresh_from_db()
                    process_course(candidate)
                if options["once"]:
                    return
                continue
            # Quiz generation runs on its own feature key/cooldown (quiz service),
            # independently of course analysis above.
            job = QuizGenerationJob.objects.filter(
                status="queued",
            ).filter(
                models_retry_ready(),
            ).order_by("created_at").first()
            if job is None:
                # As with analyses, only internal reserve deferrals may
                # override retry_at; provider and network backoffs must hold.
                for waiting_job in QuizGenerationJob.objects.filter(
                    status="queued",
                    error__startswith="Waiting for quiz-generation scheduler reserve",
                ).order_by("created_at")[:5]:
                    if self._quota_available("quiz"):
                        job = waiting_job
                        break
            if job:
                claimed = QuizGenerationJob.objects.filter(pk=job.pk, status="queued").update(status="processing")
                if claimed:
                    job.refresh_from_db()
                    process_quiz_job(job)
                if options["once"]:
                    return
            else:
                if options["once"]:
                    return
                time.sleep(3)


def models_retry_ready():
    from django.db.models import Q

    return Q(retry_at__isnull=True) | Q(retry_at__lte=timezone.now())
