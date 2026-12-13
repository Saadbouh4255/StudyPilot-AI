"""Document extraction regressions: every supported format, error codes,
and the c2-NoSQL PDF classification case (no Groq calls anywhere)."""
import io
import zipfile

from django.test import SimpleTestCase, TestCase

from studyai.document_extraction import (
    DocumentError, MAX_EXTRACTED_CHARS, detect_format, extract_document,
    supported_details,
)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
SML = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
DRAW = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"


def zip_bytes(parts):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in parts.items():
            zf.writestr(name, content)
    return buf.getvalue()


def docx_bytes():
    doc = f'''<w:document xmlns:w="{W}"><w:body>
      <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Chapitre 1 Intro</w:t></w:r></w:p>
      <w:p><w:r><w:t>Gravity keeps planets in orbit.</w:t></w:r></w:p>
      <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Mass</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>Attraction</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
      <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Chapitre 2 Suites</w:t></w:r></w:p>
      <w:p><w:r><w:t>Sequences converge.</w:t></w:r></w:p>
    </w:body></w:document>'''
    return zip_bytes({"word/document.xml": doc})


def pptx_bytes():
    def slide(*lines):
        paras = "".join(f"<a:p><a:r><a:t>{line}</a:t></a:r></a:p>" for line in lines)
        return f'<p:sld xmlns:p="urn:x" xmlns:a="{A}"><p:cSld><p:spTree>{paras}</p:spTree></p:cSld></p:sld>'
    return zip_bytes({
        "ppt/slides/slide1.xml": slide("Title Slide", "Gravity intro"),
        "ppt/slides/slide2.xml": slide("Orbits", "Planets circle the sun."),
    })


def xlsx_bytes():
    shared = f'<sst xmlns="{SML}"><si><t>Gravity</t></si><si><t>Orbit</t></si></sst>'
    workbook = (f'<workbook xmlns="{SML}" xmlns:r="{R}"><sheets>'
                f'<sheet name="Notes" sheetId="1" r:id="rId1"/></sheets></workbook>')
    rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/></Relationships>')
    sheet = (f'<worksheet xmlns="{SML}"><sheetData>'
             '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
             '<row r="2"><c r="A2" t="inlineStr"><is><t>Mass attracts</t></is></c>'
             '<c r="B2"><v>42</v></c></row>'
             '</sheetData></worksheet>')
    return zip_bytes({
        "xl/sharedStrings.xml": shared, "xl/workbook.xml": workbook,
        "xl/_rels/workbook.xml.rels": rels, "xl/worksheets/sheet1.xml": sheet,
    })


def odt_bytes():
    content = f'''<office:document xmlns:office="{OFFICE}" xmlns:text="{TEXT}" xmlns:table="{TABLE}">
      <office:body><office:text>
        <text:h>Chapitre 1</text:h><text:p>Gravity paragraph.</text:p>
        <text:h>Chapitre 2</text:h><text:p>Sequences paragraph.</text:p>
      </office:text></office:body></office:document>'''
    return zip_bytes({"content.xml": content})


def ods_bytes():
    content = f'''<office:document xmlns:office="{OFFICE}" xmlns:text="{TEXT}" xmlns:table="{TABLE}">
      <office:body><office:spreadsheet>
        <table:table table:name="Data">
          <table:table-row><table:table-cell><text:p>Gravity</text:p></table:table-cell>
          <table:table-cell><text:p>Orbit</text:p></table:table-cell></table:table-row>
        </table:table>
      </office:spreadsheet></office:body></office:document>'''
    return zip_bytes({"content.xml": content})


def odp_bytes():
    content = f'''<office:document xmlns:office="{OFFICE}" xmlns:text="{TEXT}" xmlns:draw="{DRAW}">
      <office:body><office:presentation>
        <draw:page><draw:frame><draw:text-box><text:p>Slide one title</text:p></draw:text-box></draw:frame></draw:page>
        <draw:page><draw:frame><draw:text-box><text:p>Slide two body</text:p></draw:text-box></draw:frame></draw:page>
      </office:presentation></office:body></office:document>'''
    return zip_bytes({"content.xml": content})


class FormatExtractionTests(SimpleTestCase):
    def test_docx_headings_split_units(self):
        out = extract_document(docx_bytes(), "notes.docx")
        self.assertEqual(out["format"], "docx")
        self.assertIn("Gravity keeps planets in orbit.", out["text"])
        self.assertIn("Mass | Attraction", out["text"])
        self.assertEqual(out["text"].count("\f"), 1)  # two heading units

    def test_pptx_slides_become_units(self):
        out = extract_document(pptx_bytes(), "deck.pptx")
        self.assertEqual(out["unit_kind"], "slide")
        self.assertIn("Title Slide", out["text"])
        self.assertIn("Planets circle the sun.", out["text"])
        self.assertEqual(out["text"].count("\f"), 1)

    def test_xlsx_sheet_rows_with_cell_refs(self):
        out = extract_document(xlsx_bytes(), "data.xlsx")
        self.assertEqual(out["unit_kind"], "sheet")
        self.assertIn("[Notes]", out["text"])
        self.assertIn("A1: Gravity", out["text"])
        self.assertIn("B1: Orbit", out["text"])
        self.assertIn("A2: Mass attracts", out["text"])
        self.assertIn("B2: 42", out["text"])

    def test_odt_and_ods_and_odp(self):
        odt = extract_document(odt_bytes(), "doc.odt")
        self.assertIn("Gravity paragraph.", odt["text"])
        self.assertEqual(odt["text"].count("\f"), 1)
        ods = extract_document(ods_bytes(), "sheet.ods")
        self.assertIn("Gravity | Orbit", ods["text"])
        odp = extract_document(odp_bytes(), "slides.odp")
        self.assertEqual(odp["unit_kind"], "slide")
        self.assertIn("Slide two body", odp["text"])
        self.assertEqual(odp["text"].count("\f"), 1)

    def test_txt_markdown_csv(self):
        txt = extract_document("Café résumé\nplain text".encode(), "a.txt")
        self.assertIn("Café résumé", txt["text"])
        md = extract_document(b"# Title One\nbody\n## Title Two\nmore", "a.md")
        self.assertIn("Title One", md["text"])
        self.assertNotIn("# Title", md["text"])
        csv_out = extract_document("nom;note\nAda;12\nBob;9\n".encode(), "a.csv")
        self.assertEqual(csv_out["unit_kind"], "sheet")
        self.assertIn("Ada | 12", csv_out["text"])

    def test_image_ocr_generated_picture(self):
        import importlib.util
        if importlib.util.find_spec("rapidocr_onnxruntime") is None:
            self.skipTest("rapidocr not installed")
        from PIL import Image, ImageDraw
        buf = io.BytesIO()
        img = Image.new("RGB", (900, 200), "white")
        ImageDraw.Draw(img).text((20, 80), "Gravity keeps planets in orbit", fill="black")
        img.save(buf, format="PNG")
        out = extract_document(buf.getvalue(), "scan.png")
        self.assertEqual(out["format"], "image")
        self.assertIn("Gravity", out["text"])


class FormatDetectionErrorTests(SimpleTestCase):
    def assert_code(self, code, data, name):
        with self.assertRaises(DocumentError) as ctx:
            extract_document(data, name)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    def test_unsupported_executable_lists_formats(self):
        err = self.assert_code("unsupported_format", b"MZ\x90\x00binary", "app.exe")
        self.assertIn("PDF", err.details["formats"])
        self.assertIn("20", str(err.details["max_file_mb"]))

    def test_magic_wins_pdf_named_docx(self):
        self.assertEqual(detect_format(b"%PDF-1.7 rest", "evil.docx"), "pdf")

    def test_zip_named_pdf_is_corrupted(self):
        self.assert_code("corrupted_document", zip_bytes({"a.txt": "x"}), "fake.pdf")

    def test_legacy_office_unsupported(self):
        # Legacy .doc/.ppt/.xls are supported formats now; garbage OLE
        # bytes under those extensions are corrupted, not unsupported.
        self.assert_code("corrupted_document", b"\xd0\xcf\x11\xe0" + b"\x00" * 64, "old.doc")
        self.assert_code("unsupported_format", b"\xd0\xcf\x11\xe0" + b"\x00" * 64, "old.bin")

    def test_empty_txt_is_empty_document(self):
        self.assert_code("empty_document", b"   \n\n", "empty.txt")

    def test_corrupted_docx_missing_part(self):
        self.assert_code("corrupted_document", zip_bytes({"word/other.xml": "<x/>"}), "bad.docx")

    def test_oversized_extracted_text(self):
        class Big:
            pass
        # Build text over the cap via a txt payload just over the limit.
        data = ("word " * (MAX_EXTRACTED_CHARS // 5 + 10)).encode()
        err = self.assert_code("document_too_large", data, "big.txt")
        self.assertEqual(err.details["max_chars"], MAX_EXTRACTED_CHARS)

    def test_supported_details_are_complete(self):
        details = supported_details()
        for key in ("formats", "max_file_mb", "max_chars", "max_units", "extensions"):
            self.assertIn(key, details)


class PdfClassificationTests(SimpleTestCase):
    def test_c2_like_title_pages_go_background_for_ocr_not_rejected(self):
        # c2 - NoSQL shape: rich text layer + a few thin title/diagram
        # pages with images. Not scanned-like (coverage is high), but the
        # background path is chosen so the worker can OCR the diagram
        # pages; analyze() downgrades to digital when no OCR engine exists.
        from studyai.views import _pdf_classification
        sections = ["x" * 500] * 42 + ["Title only"] * 6
        has_images = [True] * 48
        self.assertEqual(_pdf_classification(sections, has_images), (True, False))

    def test_fully_scanned_is_background(self):
        from studyai.views import _pdf_classification
        markers = ["[Page 1 contains an image that could not be read.]"] * 4
        self.assertEqual(_pdf_classification(markers, [True] * 4), (True, True))

    def test_tiny_legit_doc_stays_digital(self):
        from studyai.views import _pdf_classification
        self.assertEqual(_pdf_classification(["Real PDF course"], [False]), (False, False))


class SourceMetaTests(SimpleTestCase):
    def test_sheet_row_and_unit(self):
        from studyai.global_tutor import _source_meta_full
        text = "[Notes] A1: Gravity\nB1: Orbit\nA2: Mass\f[Data] A1: X"
        meta = _source_meta_full(text, "B1: Orbit", "sheet")
        self.assertEqual(meta["row"], 2)
        self.assertEqual(meta["unit"], "sheet")
        meta2 = _source_meta_full(text, "A1: X", "sheet")
        self.assertEqual(meta2["page"], 2)
        self.assertEqual(meta2["row"], 1)


class UploadEndpointTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User
        self.user = User.objects.create_user(username="docuploader", password="pass12345")
        self.client.force_login(self.user)
        self.captured = {}

    def _fake_run_task(self, kind, course_text, language, **kwargs):
        self.captured["text"] = course_text
        self.captured["kind"] = kind
        return {"summary": "s", "source_quote": "Gravity keeps planets in orbit.",
                "concepts": [], "revision_notes": [], "key_definitions": []}

    def _post_file(self, name, data, content_type="application/octet-stream"):
        from unittest.mock import patch
        from django.core.files.uploadedfile import SimpleUploadedFile
        with patch("studyai.views.get_service"), \
                patch("studyai.views.run_task", side_effect=self._fake_run_task):
            return self.client.post("/api/courses/analyze/", {
                "file": SimpleUploadedFile(name, data, content_type=content_type),
                "title": "Uploaded Doc", "language": "en",
            })

    def test_docx_upload_creates_course_with_format(self):
        from studyai.models import Course
        res = self._post_file("notes.docx", docx_bytes())
        self.assertEqual(res.status_code, 200, res.content)
        course = Course.objects.get(pk=res.json()["course_id"])
        self.assertEqual(course.source_format, "docx")
        self.assertIn("Gravity keeps planets in orbit.", course.content)
        self.assertEqual(course.content.count("\f"), 1)

    def test_long_docx_upload_async_path_keeps_format(self):
        # Regression (caught live in Chrome): the >MAX_COURSE_CHARS async
        # create path in _execute dropped source_format, so long DOCX
        # courses were labelled "pdf" and citations lost their unit kind.
        from studyai.models import Course
        long_text = "Gravity keeps planets in orbit. " * 400  # >10k chars
        doc = (f'<w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>{long_text}</w:t>'
               f'</w:r></w:p></w:body></w:document>')
        data = zip_bytes({"word/document.xml": doc})
        res = self._post_file("long.docx", data)
        self.assertEqual(res.status_code, 202, res.content)
        course = Course.objects.get(pk=res.json()["course_id"])
        self.assertEqual(course.source_format, "docx")
        self.assertEqual(course.analysis_state, "queued")

    def test_unsupported_executable_error_contract(self):
        res = self._post_file("app.exe", b"MZ\x90\x00binary")
        self.assertEqual(res.status_code, 400)
        err = res.json()["error"]
        self.assertEqual(err["code"], "unsupported_format")
        self.assertIn("PDF", err["details"]["formats"])
        self.assertEqual(err["details"]["max_file_mb"], 20)

    def test_corrupt_pdf_named_file(self):
        res = self._post_file("fake.pdf", b"not a pdf at all")
        self.assertEqual(res.json()["error"]["code"], "corrupted_document")

    def test_encrypted_pdf_is_protected(self):
        from pypdf import PdfWriter
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        writer.encrypt("user-password")
        buf = io.BytesIO()
        writer.write(buf)
        res = self._post_file("locked.pdf", buf.getvalue(), "application/pdf")
        self.assertEqual(res.json()["error"]["code"], "protected_document")

    def test_empty_txt_rejected(self):
        res = self._post_file("empty.txt", b"  \n\n")
        self.assertEqual(res.json()["error"]["code"], "empty_document")

    def test_oversized_file_rejected_with_limit(self):
        res = self._post_file("big.txt", b"a" * (20 * 1024 * 1024 + 1))
        self.assertEqual(res.status_code, 413)
        self.assertEqual(res.json()["error"]["code"], "file_too_large")
        self.assertEqual(res.json()["error"]["details"]["max_file_mb"], 20)

    def test_google_import_not_configured(self):
        import os
        from unittest.mock import patch
        with patch.dict(os.environ, {"GOOGLE_SERVICE_ACCOUNT_JSON": "", "GOOGLE_APPLICATION_CREDENTIALS": ""}):
            res = self.client.post("/api/courses/analyze/", data=json.dumps({
                "drive_url": "https://docs.google.com/document/d/abcdefghijklmnop123456/edit",
                "language": "en",
            }), content_type="application/json")
        self.assertEqual(res.json()["error"]["code"], "google_not_configured")

    def test_google_import_with_mocked_downloader(self):
        import json as _json
        from unittest.mock import patch
        from studyai.models import Course
        with patch("studyai.views.get_service"), \
                patch("studyai.views.run_task", side_effect=self._fake_run_task), \
                patch("studyai.views._google_export_downloader", return_value=(docx_bytes(), "from-drive.docx")):
            res = self.client.post("/api/courses/analyze/", data=_json.dumps({
                "drive_url": "https://docs.google.com/document/d/abcdefghijklmnop123456/edit",
                "language": "en",
            }), content_type="application/json")
        self.assertEqual(res.status_code, 200, res.content)
        course = Course.objects.get(pk=res.json()["course_id"])
        self.assertEqual(course.source_format, "docx")


class TutorAttachmentTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User
        self.user = User.objects.create_user(username="tutorowner", password="pass12345")
        self.other = User.objects.create_user(username="tutorother", password="pass12345")
        self.client.force_login(self.user)

    def test_attach_list_retrieve_delete_lifecycle(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        res = self.client.post("/api/tutor/attachments/", {
            "file": SimpleUploadedFile("notes.txt", b"Gravity keeps planets in orbit. Mass attracts mass.",
                                       content_type="text/plain"),
        })
        self.assertEqual(res.status_code, 201, res.content)
        att_id = res.json()["id"]
        listing = self.client.get("/api/tutor/attachments/")
        self.assertEqual(len(listing.json()["items"]), 1)
        from studyai.global_tutor import retrieve_library_passages
        passages = retrieve_library_passages(self.user, "gravity orbit planets")
        self.assertTrue(any(p["kind"] == "attachment" for p in passages))
        # Other user cannot delete it
        from django.test import Client
        other_client = Client()
        other_client.force_login(self.other)
        self.assertEqual(other_client.delete(f"/api/tutor/attachments/{att_id}/").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/tutor/attachments/{att_id}/").status_code, 200)
        self.assertEqual(self.client.get("/api/tutor/attachments/").json()["items"], [])


import json  # noqa: E402


class LegacyFormatTests(SimpleTestCase):
    """Real legacy-binary fixtures (Apache POI samples, see POI-LICENSE.txt
    in fixtures/) plus a generated .xls — zero-regression coverage for
    DOC/PPT/XLS/TSV support."""

    def _fixture(self, name):
        import pathlib
        return (pathlib.Path(__file__).parent / "fixtures" / name).read_bytes()

    def test_legacy_doc_extraction(self):
        out = extract_document(self._fixture("legacy-word.doc"), "legacy.doc")
        self.assertEqual(out["format"], "doc")
        self.assertIn("test of reviewing", out["text"])
        self.assertIn("Unicode", out["text"])

    def test_legacy_ppt_extraction_per_slide(self):
        out = extract_document(self._fixture("legacy-slides.ppt"), "legacy.ppt")
        self.assertEqual(out["format"], "ppt")
        self.assertEqual(out["unit_kind"], "slide")
        self.assertGreaterEqual(out["text"].count("\f"), 1)
        self.assertIn("test title", out["text"])
        self.assertIn("page two", out["text"])

    def test_legacy_xls_extraction_with_cell_refs(self):
        out = extract_document(self._fixture("sample.xls"), "sample.xls")
        self.assertEqual(out["format"], "xls")
        self.assertEqual(out["unit_kind"], "sheet")
        self.assertIn("[Notes]", out["text"])
        self.assertIn("A1: Gravity", out["text"])
        self.assertIn("B2: 42", out["text"])
        self.assertIn("café", out["text"])

    def test_tsv_extraction(self):
        out = extract_document("nom\tvaleur\nAda\t12\n".encode(), "data.tsv")
        self.assertEqual(out["format"], "tsv")
        self.assertIn("Ada | 12", out["text"])


class FormatFunnelTests(TestCase):
    """Every AI feature receives extracted content through course_context
    (or the compact-progress fallback); prove newly supported formats flow
    through that funnel with their unit separators intact."""

    def setUp(self):
        from django.contrib.auth.models import User
        self.user = User.objects.create_user(username="funnelowner", password="pass12345")

    def _course(self, title, data, filename):
        from studyai.models import Course
        out = extract_document(data, filename)
        return Course.objects.create(
            owner=self.user, title=title, content=out["text"],
            content_hash=title.lower().replace(" ", "-") + "-hash",
            language="en", analysis_state="ready", source_format=out["format"])

    def test_all_feature_kinds_receive_pptx_content(self):
        from studyai.course_processing import course_context
        course = self._course("Deck", pptx_bytes(), "deck.pptx")
        kinds = ["analysis", "quiz", "tutor", "teach_back", "explanation",
                 "knowledge_dna", "exam_rescue", "follow_ups",
                 "corrective_practice", "mistake_diagnosis", "offline_study_pack"]
        for kind in kinds:
            with self.subTest(kind=kind):
                self.assertIn("Planets circle the sun.", course_context(course, kind, "orbits sun planets"))

    def test_progress_fallback_receives_xlsx_content(self):
        from studyai.views import _compact_progress_context
        course = self._course("SheetCourse", xlsx_bytes(), "data.xlsx")
        brief = _compact_progress_context(self.user, course)
        self.assertIn("Gravity", brief)

    def test_retrieval_reports_slide_and_sheet_locations(self):
        from studyai.global_tutor import retrieve_library_passages
        pptx_course = self._course("Deck2", pptx_bytes(), "deck2.pptx")
        passages = retrieve_library_passages(self.user, "planets circle sun")
        slide_passages = [p for p in passages if p["course_id"] == str(pptx_course.id)]
        self.assertTrue(slide_passages)
        self.assertTrue(any(p["unit"] == "slide" and p["page"] for p in slide_passages))
        xlsx_course = self._course("Sheet2", xlsx_bytes(), "data2.xlsx")
        passages = retrieve_library_passages(self.user, "gravity orbit mass attracts")
        sheet_passages = [p for p in passages if p["course_id"] == str(xlsx_course.id)]
        self.assertTrue(sheet_passages)
        self.assertTrue(any(p["unit"] == "sheet" and p["row"] for p in sheet_passages))
