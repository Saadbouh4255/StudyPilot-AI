"""Run one worker per backend database to process long courses in the background."""

import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from studyai.course_processing import process_course
from studyai.models import Course


class Command(BaseCommand):
    help = "Process queued long-course analyses. Run alongside Django; jobs resume after restart."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Process one available job and exit.")

    def handle(self, *args, **options):
        # Only one worker should run against this SQLite database.
        Course.objects.filter(analysis_state="processing").update(analysis_state="queued")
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
            else:
                if options["once"]:
                    return
                time.sleep(3)
