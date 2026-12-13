import io
import os
import shutil
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from unittest import skipUnless

from django.test import TestCase, override_settings

from studyai import views as views_module
from studyai.views import _extract_pdf_sections

LONG = "Gravity keeps planets in orbit and mass attracts mass across distance in space."


def _render_text_image(lines):
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 44)
    img = Image.new("RGB", (1600, 120 * len(lines) + 80), "white")
    draw = ImageDraw.Draw(img)
    y = 40
    for line in lines:
        draw.text((30, y), line, fill="black", font=font)
        y += 120
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()


class OcrLanguageAccuracyTests(TestCase):
    """Measured OCR accuracy per language on generated document images
    (engine: system Tesseract when available, else RapidOCR — which has
    no Arabic model, so the Arabic case requires Tesseract ara)."""

    def _ratio(self, expected, got):
        import difflib, re
        norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()
        return difflib.SequenceMatcher(None, norm(expected), norm(got)).ratio()

    def test_english_image_accuracy(self):
        from studyai.document_extraction import extract_document
        lines = ["Gravity keeps planets in orbit", "Mass attracts mass across distance"]
        out = extract_document(_render_text_image(lines), "en.png")["text"]
        self.assertGreaterEqual(self._ratio(" ".join(lines), out), 0.85)

    def test_french_image_accuracy(self):
        from studyai.document_extraction import extract_document
        lines = ["Les bases de données orientées documents", "MongoDB conserve les documents en JSON"]
        out = extract_document(_render_text_image(lines), "fr.png")["text"]
        self.assertGreaterEqual(self._ratio(" ".join(lines), out), 0.85)

    def test_arabic_image_accuracy_with_tesseract(self):
        import subprocess

        ok, cmd = _tesseract_available()
        if not ok:
            self.skipTest("tesseract binary not available")
        env = dict(os.environ)
        extracted = "/tmp/opencode/tess/root"
        if os.path.isdir(extracted):
            env.setdefault("TESSDATA_PREFIX", f"{extracted}/usr/share/tesseract-ocr/5/tessdata")
            env["LD_LIBRARY_PATH"] = f"{extracted}/usr/lib/x86_64-linux-gnu:" + env.get("LD_LIBRARY_PATH", "")
        listed = subprocess.run([cmd, "--list-langs"], capture_output=True, text=True, env=env)
        if "ara" not in listed.stdout:
            self.skipTest("tesseract ara traineddata not available")
        import arabic_reshaper
        from bidi.algorithm import get_display

        lines = ["الجاذبية تحافظ على الكواكب في مداراتها", "الكتلة تجذب الكتل عبر المسافة"]
        reshaped = [get_display(arabic_reshaper.reshape(line)) for line in lines]
        from studyai.document_extraction import ocr_image_bytes

        with patch.dict(os.environ, {"TESSERACT_CMD": cmd,
                                     "TESSDATA_PREFIX": env.get("TESSDATA_PREFIX", ""),
                                     "LD_LIBRARY_PATH": env.get("LD_LIBRARY_PATH", "")}):
            got = ocr_image_bytes(_render_text_image(reshaped), "ara")
        # PIL draws the reshaped string left-to-right, so Tesseract may
        # return words in reverse order; recognize each word either way.
        hits = 0
        for word in " ".join(lines).split():
            if word in got or word[::-1] in got:
                hits += 1
        self.assertGreaterEqual(hits, 6, f"got: {got!r}")


class OcrFallbackUnitTests(TestCase):
    def _reader(self, n=2):
        return SimpleNamespace(pages=[object() for _ in range(n)])

    def test_scanned_page_recovered_by_ocr(self):
        reader = self._reader(2)
        with patch.object(views_module, "_extract_page_text", side_effect=[LONG, ""]), \
                patch.object(views_module, "_ocr_page_text", return_value="OCR recovered scanned gravity text here.") as mock_ocr:
            sections, unreadable, ocr_pages = _extract_pdf_sections(reader, "/tmp/x.pdf", "fra")
        self.assertEqual(sections[0], LONG)
        self.assertEqual(sections[1], "OCR recovered scanned gravity text here.")
        self.assertEqual(unreadable, [])
        mock_ocr.assert_called_once_with("/tmp/x.pdf", 2, "fra")
        self.assertEqual(ocr_pages, [2])

    def test_unreadable_page_marked_not_dropped(self):
        reader = self._reader(2)
        with patch.object(views_module, "_extract_page_text", side_effect=["", ""]), \
                patch.object(views_module, "_ocr_page_text", return_value=""):
            sections, unreadable, ocr_pages = _extract_pdf_sections(reader, "/tmp/x.pdf", "fra")
        self.assertEqual(unreadable, [1, 2])
        self.assertIn("could not be read", sections[0])
        self.assertIn("could not be read", sections[1])

    def test_no_ocr_languages_skips_ocr_entirely(self):
        reader = self._reader(1)
        with patch.object(views_module, "_extract_page_text", return_value=""), \
                patch.object(views_module, "_ocr_page_text") as mock_ocr:
            sections, unreadable, ocr_pages = _extract_pdf_sections(reader, "/tmp/x.pdf", None)
        mock_ocr.assert_not_called()
        self.assertEqual(unreadable, [1])


def _tesseract_available():
    cmd = os.getenv("TESSERACT_CMD") or shutil.which("tesseract") or "/tmp/opencode/tess/root/usr/bin/tesseract"
    return os.path.exists(cmd), cmd


@skipUnless(_tesseract_available()[0], "local tesseract binary not available")
class OcrIntegrationTests(TestCase):
    def setUp(self):
        extracted = "/tmp/opencode/tess/root"
        if os.path.isdir(extracted):
            os.environ.setdefault("TESSDATA_PREFIX", f"{extracted}/usr/share/tesseract-ocr/5/tessdata")
            os.environ["LD_LIBRARY_PATH"] = f"{extracted}/usr/lib/x86_64-linux-gnu:" + os.environ.get("LD_LIBRARY_PATH", "")
        self.user = User.objects.create_user(username="reader", password="some-valid-pass123")
        self.client.force_login(self.user)
        views_module._tess_langs_cache = None

    def _scanned_pdf_bytes(self):
        from PIL import Image, ImageDraw, ImageFont
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        image = Image.new("RGB", (1600, 400), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 44)
        draw.text((30, 60), "Gravity keeps planets in orbit", fill="black", font=font)
        draw.text((30, 180), "Mass attracts mass across distance.", fill="black", font=font)
        path = "/tmp/opencode/ocr-test-page.png"
        image.save(path)
        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=A4)
        pdf.drawImage(path, 0, A4[1] - 400, width=1600, height=400)
        pdf.showPage()
        pdf.save()
        return buffer.getvalue()

    def test_scanned_pdf_text_recovered_via_ocr(self):
        _, cmd = _tesseract_available()
        captured = {}

        def fake_run_task(kind, course_text, language, **kwargs):
            captured["text"] = course_text
            return {"summary": "s", "source_quote": "Gravity",
                    "concepts": [], "revision_notes": [], "key_definitions": []}

        with override_settings(TESSERACT_CMD=cmd):
            views_module._tess_langs_cache = None
            response = self.client.post("/api/courses/analyze/", {
                "file": SimpleUploadedFile("scanned.pdf", self._scanned_pdf_bytes(), content_type="application/pdf"),
                "title": "Scanned gravity", "language": "en",
            })
        # OCR uploads return immediately (202 queued); extraction happens in
        # the background worker, which then analyzes the recovered text.
        self.assertEqual(response.status_code, 202, response.content)
        from studyai.course_processing import process_course
        from studyai.models import Course

        course = Course.objects.get(id=response.json()["course_id"])
        self.assertEqual(course.content, "")
        self.assertTrue(course.source_pdf_path)
        with override_settings(TESSERACT_CMD=cmd), \
                patch("studyai.course_processing.run_task", side_effect=fake_run_task):
            views_module._tess_langs_cache = None
            process_course(course, service=Mock())
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "ready", course.analysis_error)
        self.assertIn("Gravity", course.content)
        self.assertIn("Gravity", captured.get("text", ""))
