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

    def handle(self, *args, **options):
        # Only one worker should run against this SQLite database.
        Course.objects.filter(analysis_state__in=["processing", "extracting"]).update(analysis_state="queued")
        QuizGenerationJob.objects.filter(status="processing").update(status="queued")
        while True:
            candidate = Course.objects.filter(
                analysis_state="queued", analysis_retry_at__lte=timezone.now(),
            ).order_by("created_at").first()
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
