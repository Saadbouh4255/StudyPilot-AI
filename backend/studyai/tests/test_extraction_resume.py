"""Regression tests for the 2026-12-14 production incident:

Render OOM-killed the shared 512 MiB container during parallel in-process
RapidOCR (4 fresh engines ≈ 1.4 GB RSS), restarting extraction from
page 0 in a loop (85% -> 0%) with 502s at the edge. Fixes covered here:
RapidOCR runs in an isolated, serialized child process; extraction
checkpoints per page in PostgreSQL and resumes; extraction attempts are
bounded; processing retries back off exponentially.
"""
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from studyai import views as views_module
from studyai.course_processing import _extract_course_text, process_course
from studyai.document_extraction import _ocr_with_rapidocr
from studyai.groq import GroqError
from studyai.models import Course
from studyai.views import _extract_pdf_sections, _ocr_worker_count

LONG = "Gravity keeps planets in orbit and mass attracts mass across distance in space."


class RapidocrIsolationTests(TestCase):
    def test_rapidocr_runs_in_child_process(self):
        fake = Mock(returncode=0, stdout="ocr text recovered")
        with patch("studyai.document_extraction.subprocess.run", return_value=fake) as run:
            self.assertEqual(_ocr_with_rapidocr("/tmp/page.png"), "ocr text recovered")
        argv = run.call_args[0][0]
        self.assertIn("studyai.ocr_subprocess", argv)
        self.assertEqual(run.call_args[1]["env"]["OMP_NUM_THREADS"], "1")

    def test_rapidocr_child_failure_returns_none_not_crash(self):
        # OOM-killed child (137) / crashed child (3): caller gets None and
        # marks the page unreadable instead of dying with the container.
        for code in (137, 3):
            fake = Mock(returncode=code, stdout="")
            with patch("studyai.document_extraction.subprocess.run", return_value=fake):
                self.assertIsNone(_ocr_with_rapidocr("/tmp/page.png"))

    def test_rapidocr_path_is_always_serialized(self):
        self.assertEqual(_ocr_worker_count(None), 1)
        self.assertEqual(_ocr_worker_count(""), 1)
        self.assertGreaterEqual(_ocr_worker_count("fra"), 1)
        self.assertLessEqual(_ocr_worker_count("fra"), 4)


class ExtractionCheckpointTests(TestCase):
    def _reader(self, n=3):
        return SimpleNamespace(pages=[object() for _ in range(n)])

    def test_completed_pages_are_not_redone_on_resume(self):
        reader = self._reader(3)
        checkpointed = []
        with patch.object(views_module, "_extract_page_text",
                          side_effect=[LONG, LONG]), \
                patch.object(views_module, "_ocr_page_text",
                             return_value="OCR recovered text") as mock_ocr:
            sections, unreadable, ocr_pages = _extract_pdf_sections(
                reader, "/tmp/x.pdf", "fra",
                completed={1: "previously OCR'd page text"},
                on_page=lambda i, t: checkpointed.append((i, t)))
        mock_ocr.assert_not_called()
        self.assertEqual(sections[1], "previously OCR'd page text")
        self.assertEqual(unreadable, [])
        # Checkpoint fires for newly finished pages only (0 and 2).
        self.assertEqual([i for i, _ in checkpointed], [0, 2])

    def test_ocr_result_is_checkpointed_for_restart(self):
        reader = self._reader(2)
        checkpointed = {}
        ocr_text = "OCR recovered scanned gravity text from the scanned page."
        with patch.object(views_module, "_extract_page_text", side_effect=[LONG, ""]), \
                patch.object(views_module, "_ocr_page_text", return_value=ocr_text):
            sections, _, _ = _extract_pdf_sections(
                reader, "/tmp/x.pdf", "fra",
                on_page=lambda i, t: checkpointed.update({i: t}))
        self.assertEqual(checkpointed[1], ocr_text)
        self.assertEqual(sections[1], checkpointed[1])


class BoundedExtractionAttemptsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="reader", password="some-valid-pass123")

    def _course(self, **kw):
        defaults = dict(
            owner=self.user, title="c2-like", content="", source_format="pdf",
            source_pdf_path="/nonexistent/course.pdf",
            analysis_state="queued", analysis_progress=41, analysis_total=48,
        )
        defaults.update(kw)
        return Course.objects.create(**defaults)

    def test_exhausted_attempts_fail_clearly_without_extraction(self):
        course = self._course(analysis_retry_count=5)
        self.assertFalse(_extract_course_text(course))
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "failed")
        self.assertEqual(course.analysis_error_code, "unreadable_document")
        self.assertIn("several attempts", course.analysis_error)

    def test_resume_increments_attempt_counter(self):
        course = self._course(analysis_retry_count=0)
        self.assertFalse(_extract_course_text(course))  # missing file -> fails
        course.refresh_from_db()
        self.assertEqual(course.analysis_retry_count, 1)


class ExponentialBackoffTests(TestCase):
    def test_processing_retry_delay_doubles(self):
        user = User.objects.create_user(username="reader", password="some-valid-pass123")
        text = "Gravity explains planetary orbits and tides across the oceans.\n" * 60
        course = Course.objects.create(
            owner=user, title="Backoff course", content=text,
            content_hash="backoff-hash", analysis_state="queued",
            analysis_progress=0, analysis_total=1, analysis_chunk_chars=4000)
        service = Mock()
        service.chat.side_effect = GroqError("invalid_response", "bad chunk")
        process_course(course, service=service)
        course.refresh_from_db()
        first_delay = (course.analysis_retry_at - timezone.now()).total_seconds()
        self.assertTrue(25 <= first_delay <= 40, first_delay)
        self.assertEqual(course.analysis_retry_count, 1)

        course.analysis_state = "processing"
        course.save(update_fields=["analysis_state"])
        process_course(course, service=service)
        course.refresh_from_db()
        second_delay = (course.analysis_retry_at - timezone.now()).total_seconds()
        self.assertTrue(50 <= second_delay <= 75, second_delay)
        self.assertEqual(course.analysis_retry_count, 2)
