"""Server-generated, user-scoped PDF reports. No client-supplied report content."""

import os
from io import BytesIO
from pathlib import Path
from uuid import UUID
from xml.sax.saxutils import escape

import arabic_reshaper
from bidi.algorithm import get_display
from django.http import HttpResponse
from django.views.decorators.http import require_GET
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate

from .models import Course, QuizAttempt
from .premium import authenticated, error, profile_for, statistics


def _font():
    candidates = [
        os.getenv("PDF_FONT_PATH", ""),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            if "StudyPilotUnicode" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("StudyPilotUnicode", candidate))
            return "StudyPilotUnicode"
    return "Helvetica"


def _text(value, rtl=False):
    text = str(value)
    if rtl:
        text = get_display(arabic_reshaper.reshape(text))
    return escape(text).replace("\n", "<br/>")


@require_GET
@authenticated
def export(request):
    kind = request.GET.get("type")
    if kind not in ("summary", "notes", "quiz", "results", "analytics"):
        return error("invalid_input", "Choose summary, notes, quiz, results or analytics.")
    course = None
    if kind in ("summary", "notes", "quiz"):
        try:
            course = Course.objects.filter(owner=request.user, pk=UUID(request.GET.get("course_id", ""))).first()
        except (ValueError, TypeError, AttributeError):
            course = None
        if course is None:
            return error("not_found", "Course not found.", 404)
        if course.analysis_state != "ready":
            return error("course_not_ready", "This course is still being analyzed.", 409)
    if kind == "quiz" and not course.quizzes.exists():
        return error("not_found", "Generate a quiz before exporting it.", 404)

    rtl = profile_for(request.user).language == "ar"
    font = _font()
    base = ParagraphStyle("base", fontName=font, fontSize=10, leading=17, textColor=colors.HexColor("#233149"),
                          spaceAfter=9, alignment=TA_RIGHT if rtl else TA_LEFT, wordWrap="CJK")
    heading = ParagraphStyle("heading", parent=base, fontSize=16, leading=23,
                             textColor=colors.HexColor("#102951"), spaceBefore=16, spaceAfter=12)
    title_style = ParagraphStyle("title", parent=heading, fontSize=23, leading=29, spaceBefore=0)
    small = ParagraphStyle("small", parent=base, fontSize=8, textColor=colors.HexColor("#53657F"))
    story = []

    def paragraph(text, style=base):
        story.append(Paragraph(_text(text, rtl), style))

    def section(text):
        paragraph(text, heading)

    paragraph("StudyPilot AI  /  " + kind.replace("_", " ").title(), title_style)
    paragraph(f"Student: {request.user.username}", small)
    if course:
        paragraph(f"Course: {course.title}", small)
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#DCE5F2")))
    if kind == "summary":
        section("Course summary")
        if course.analysis.get("sections"):
            for item in course.analysis["sections"]:
                section(f"Section {item['number']}")
                paragraph(item["summary"])
                paragraph(f"Source: {item['source_quote']}", small)
        else:
            paragraph(course.analysis.get("summary", "No summary available."))
        for concept in course.analysis.get("concepts", []):
            section(concept.get("title", "Concept"))
            paragraph(concept.get("detail", ""))
            paragraph(f"Source: {concept.get('source_quote', '')}", small)
    elif kind == "notes":
        section("Revision notes")
        for note in course.analysis.get("revision_notes", []):
            section(note.get("title", "Note"))
            paragraph(note.get("detail", ""))
            paragraph(f"Source: {note.get('source_quote', '')}", small)
    elif kind == "quiz":
        for quiz in course.quizzes.order_by("-created_at"):
            section(f"Quiz · {quiz.created_at:%d %b %Y}")
            for number, question in enumerate(quiz.questions, 1):
                paragraph(f"{number}. {question['question']}")
                for index, option in enumerate(question["options"]):
                    paragraph(f"   {chr(65 + index)}. {option}")
                paragraph(f"Answer: {chr(65 + question['correct_index'])} · {question['explanation']}", small)
    elif kind == "results":
        section("Quiz results")
        attempts = QuizAttempt.objects.filter(user=request.user).select_related("quiz__course").order_by("-completed_at")
        for attempt in attempts:
            section(f"{attempt.quiz.course.title} · {attempt.correct}/{attempt.total}")
            paragraph(attempt.completed_at.strftime("%d %b %Y"), small)
            for question, answer in zip(attempt.quiz.questions, attempt.answers):
                paragraph(question["question"])
                paragraph(f"Your answer: {question['options'][answer]} · Correct: "
                          f"{question['options'][question['correct_index']]}", small)
        if not attempts.exists():
            paragraph("No completed quizzes yet.")
    else:
        section("Learning analytics")
        stats = statistics(request.user)
        for label, value in (
            ("XP", stats["xp"]), ("Level", stats["level"]), ("Learning streak (days)", stats["streak"]),
            ("Courses analyzed", stats["courses"]), ("Quizzes completed", stats["quizzes_completed"]),
            ("Correct answers", f"{stats['correct_answers']}/{stats['total_answers']}"),
            ("Accuracy", f"{stats['accuracy']}%"),
        ):
            paragraph(f"{label}: {value}")
        section("Achievements")
        for badge in stats["badges"]:
            paragraph(f"{badge['label']} — {badge['description']}")
        if not stats["badges"]:
            paragraph("Your achievements will appear here after you study.")

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=45, rightMargin=45,
                            topMargin=55, bottomMargin=55, title=f"StudyPilot {kind}")

    def footer(canvas, document):
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#53657F"))
        canvas.drawString(45, 30, "StudyPilot AI  ·  Your learning, in focus")
        canvas.drawRightString(A4[0] - 45, 30, str(document.page))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="studypilot-{kind}.pdf"'
    response["X-Content-Type-Options"] = "nosniff"
    return response
