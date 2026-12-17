"""Run one worker per backend database to process long courses in the background."""

import gc
import os
import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from studyai.course_processing import process_course, process_quiz_job
from studyai.models import Course, QuizGenerationJob

# Memory hygiene for the 512 MiB Render Free container, shared with the
# web process: a long-lived worker accumulates arenas/caches until the
# cgroup OOM-kills the whole instance (observed 2026-12-17 18:22Z after
# ~80 min of heavy use). Recycling BETWEEN jobs is safe: all progress is
# checkpointed in the database and the supervisor restarts this process
# 5s after any exit; in-flight states reset to queued on startup.
_RECYCLE_AFTER_JOBS = 20
_RECYCLE_RSS_MB = 260


def _rss_mb():
    try:
        with open("/proc/self/statm") as fh:
            resident_pages = int(fh.read().split()[1])
        return resident_pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024)
    except Exception:  # noqa: BLE001 - non-Linux/dev fallback: rely on job count
        return 0.0


def _should_recycle(jobs_done, rss_mb):
    return jobs_done >= _RECYCLE_AFTER_JOBS or rss_mb > _RECYCLE_RSS_MB


class Command(BaseCommand):
    help = "Process queued long-course analyses. Run alongside Django; jobs resume after restart."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Process one available job and exit.")

    def handle(self, *args, **options):
        # Only one worker should run against this SQLite database.
        Course.objects.filter(analysis_state__in=["processing", "extracting"]).update(analysis_state="queued")
        QuizGenerationJob.objects.filter(status="processing").update(status="queued")
        jobs_done = 0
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
                    jobs_done += 1
                if options["once"]:
                    return
                gc.collect()
                if _should_recycle(jobs_done, _rss_mb()):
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
                    jobs_done += 1
                if options["once"]:
                    return
                gc.collect()
                if _should_recycle(jobs_done, _rss_mb()):
                    return
            else:
                if options["once"]:
                    return
                time.sleep(3)


def models_retry_ready():
    from django.db.models import Q

    return Q(retry_at__isnull=True) | Q(retry_at__lte=timezone.now())
