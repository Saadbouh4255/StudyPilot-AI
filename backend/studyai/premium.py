"""Student accounts, real learning progress, search and downloadable reports."""

import json
import re
from datetime import timedelta
from functools import wraps
from uuid import UUID

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .models import (
    Course, LearningActivity, MistakeCase, MistakeObservation, Quiz, QuizAttempt,
    StudentProfile, TutorMessage,
)
from .learning import record_quiz_evidence


def error(code, message, status=400):
    return JsonResponse({"error": {"code": code, "message": message}}, status=status)


def authenticated(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return error("authentication_required", "Please sign in to continue.", 401)
        return view(request, *args, **kwargs)
    return wrapped


def body(request):
    if request.content_type != "application/json":
        raise ValueError("Send a JSON body.")
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        raise ValueError("Invalid JSON body.") from None
    if not isinstance(data, dict):
        raise ValueError("The request must be an object.")
    return data


def owned_course(user, course_id):
    return Course.objects.filter(owner=user, pk=course_id).first()


def profile_for(user):
    return StudentProfile.objects.get_or_create(user=user)[0]


def profile_data(user):
    profile = profile_for(user)
    return {
        "username": user.username, "goals": profile.goals,
        "language": profile.language, "subjects": profile.subjects,
        "study_minutes": profile.study_minutes, "onboarded": profile.onboarded,
    }


@require_GET
@ensure_csrf_cookie
def csrf(request):
    return JsonResponse({"ok": True})


_INVISIBLE_CHARS = re.compile("[\u200b-\u200f\ufeff\u2060\u00ad]")


def _clean_username(value):
    # iOS keyboards/autofill can insert zero-width format characters that
    # are invisible in the field but fail the username regex (observed in
    # production 2026-12-15: "roro" + ZWSP rejected, login 401). Remove
    # them, then trim ordinary whitespace. Passwords are never touched.
    if not isinstance(value, str):
        return value
    return _INVISIBLE_CHARS.sub("", value).strip()


@require_POST
def register(request):
    try:
        data = body(request)
        username = _clean_username(data.get("username", ""))
        password = data.get("password", "")
        if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_]{3,50}", username):
            return error("username_invalid", "Use a username of 3–50 letters, numbers or underscores.")
        if not isinstance(password, str):
            return error("password_invalid", "Enter a password.")
        try:
            validate_password(password, user=User(username=username))
        except ValidationError as exc:
            joined = " ".join(exc.messages)
            lowered = joined.lower()
            if "too similar" in lowered:
                return error("password_similar", "The password is too similar to the username.")
            if "too common" in lowered:
                return error("password_common", "This password is too common.")
            if "too short" in lowered:
                return error("password_short", "This password is too short. It must contain at least 8 characters.")
            if "entirely numeric" in lowered:
                return error("password_numeric", "This password is entirely numeric.")
            return error("password_invalid", joined)
        if User.objects.filter(username__iexact=username).exists():
            return error("username_taken", "This username is already taken.")
        with transaction.atomic():
            user = User.objects.create_user(username=username, password=password)
            profile_for(user)
        login(request, user)
        return JsonResponse(profile_data(user), status=201)
    except IntegrityError:
        return error("username_taken", "This username is already taken.")


@require_POST
def sign_in(request):
    try:
        data = body(request)
        if not isinstance(data.get("username"), str) or not isinstance(data.get("password"), str):
            raise ValueError("Enter a username and password.")
        cleaned = _clean_username(data["username"])
        user = authenticate(request, username=cleaned, password=data["password"])
        if user is None:
            # Mobile keyboards often autocapitalize the first letter; a
            # case-insensitive lookup stays secure (password is still
            # verified by authenticate against the canonical username).
            match = User.objects.filter(username__iexact=cleaned).first()
            if match is not None:
                user = authenticate(request, username=match.get_username(), password=data["password"])
        if user is None:
            return error("invalid_credentials", "Incorrect username or password.", 401)
        login(request, user)
        return JsonResponse(profile_data(user))
    except ValueError as exc:
        return error("invalid_input", str(exc))


@require_POST
@authenticated
def sign_out(request):
    logout(request)
    return JsonResponse({"ok": True})


@require_GET
def me(request):
    # Anonymous probe at app boot: answer 200 (not 401) so the console
    # stays clean for signed-out visits. The frontend treats a payload
    # without a username as signed out.
    if not request.user.is_authenticated:
        return JsonResponse({"authenticated": False})
    return JsonResponse(profile_data(request.user))


@require_http_methods(["GET", "POST"])
@authenticated
def onboarding(request):
    if request.method == "GET":
        return JsonResponse(profile_data(request.user))
    try:
        data = body(request)
        goals = data.get("goals", "")
        subjects = data.get("subjects", [])
        minutes = data.get("study_minutes")
        if not isinstance(goals, str) or not goals.strip() or len(goals) > 500:
            raise ValueError("Describe your learning goals (up to 500 characters).")
        if data.get("language") not in ("en", "fr", "ar"):
            raise ValueError("Choose English, French or Arabic.")
        if (not isinstance(subjects, list) or len(subjects) > 10
                or any(not isinstance(s, str) or not s.strip() or len(s) > 50 for s in subjects)):
            raise ValueError("Choose up to ten subjects.")
        if type(minutes) is not int or not 10 <= minutes <= 480:
            raise ValueError("Daily study time must be between 10 and 480 minutes.")
        profile = profile_for(request.user)
        profile.goals = goals.strip()
        profile.language = data["language"]
        profile.subjects = [s.strip() for s in subjects]
        profile.study_minutes = minutes
        profile.onboarded = True
        profile.save()
        return JsonResponse(profile_data(request.user))
    except ValueError as exc:
        return error("invalid_input", str(exc))


def course_data(course):
    return {
        "id": str(course.id), "title": course.title, "analysis": course.analysis,
        "status": course.analysis_state, "progress": course.analysis_progress,
        "total": course.analysis_total, "message": course.analysis_error,
        "created_at": course.created_at.isoformat(),
        "quizzes": [{
            "id": str(quiz.id), "created_at": quiz.created_at.isoformat(),
            "questions": public_questions(quiz.questions),
        } for quiz in course.quizzes.all()],
    }


def public_questions(questions):
    return [{"question": item["question"], "options": item["options"]} for item in questions]


@require_GET
@authenticated
def courses(request):
    entries = Course.objects.filter(owner=request.user).prefetch_related("quizzes").order_by("-created_at")
    return JsonResponse({"courses": [course_data(c) for c in entries]})


@require_GET
@authenticated
def conversations(request):
    messages = TutorMessage.objects.filter(user=request.user).select_related("course").order_by("-created_at")[:100]
    return JsonResponse({"conversations": [{
        "id": m.id, "course_id": str(m.course_id) if m.course_id else None,
        "course_title": m.course.title if m.course_id else "",
        "question": m.question, "answer": m.answer, "source_quote": m.source_quote,
        "sources": m.sources or [], "basis": m.basis,
        "created_at": m.created_at.isoformat(),
    } for m in messages]})


def award(user, key, xp):
    # Event keys derive only from server-created objects; retrying a request cannot earn XP twice.
    LearningActivity.objects.get_or_create(user=user, event_key=key, defaults={"xp": xp})


def statistics(user):
    activities = LearningActivity.objects.filter(user=user)
    xp = sum(activities.values_list("xp", flat=True))
    dates = set(timezone.localtime(a.created_at).date() for a in activities)
    today = timezone.localdate()
    cursor = today if today in dates else today - timedelta(days=1)
    streak = 0
    while cursor in dates:
        streak += 1
        cursor -= timedelta(days=1)
    attempts = list(QuizAttempt.objects.filter(user=user))
    course_count = Course.objects.filter(owner=user, analysis_state="ready").count()
    correct = sum(a.correct for a in attempts)
    total = sum(a.total for a in attempts)
    badges = []
    if course_count:
        badges.append({"id": "first_course", "label": "First steps", "description": "Analyzed a course"})
    if attempts:
        badges.append({"id": "first_quiz", "label": "Knowledge seeker", "description": "Completed a quiz"})
    if any(a.correct == a.total for a in attempts):
        badges.append({"id": "perfect_quiz", "label": "Perfect score", "description": "Got every answer right"})
    if len(attempts) >= 5:
        badges.append({"id": "five_quizzes", "label": "Quiz explorer", "description": "Completed five quizzes"})
    if streak >= 3:
        badges.append({"id": "three_day_streak", "label": "On a roll", "description": "Studied three days in a row"})
    if streak >= 7:
        badges.append({"id": "seven_day_streak", "label": "Dedicated learner", "description": "Studied seven days in a row"})
    return {
        "xp": xp, "level": xp // 100 + 1, "next_level_xp": 100 - xp % 100,
        "streak": streak, "courses": course_count, "quizzes_completed": len(attempts),
        "correct_answers": correct, "total_answers": total,
        "accuracy": round(correct / total * 100) if total else 0,
        "badges": badges,
    }


@require_GET
@authenticated
def dashboard(request):
    recent_courses = list(Course.objects.filter(owner=request.user, analysis_state="ready").order_by("-created_at")[:4])
    attempts = QuizAttempt.objects.filter(user=request.user).select_related("quiz__course").order_by("-completed_at")[:5]
    return JsonResponse({
        "profile": profile_data(request.user), "stats": statistics(request.user),
        "recent_courses": [{"id": str(c.id), "title": c.title, "summary": c.analysis.get("summary", "")}
                           for c in recent_courses],
        "recent_results": [{"id": str(a.id), "quiz_id": str(a.quiz_id),
                            "course_id": str(a.quiz.course_id), "course_title": a.quiz.course.title,
                            "correct": a.correct, "total": a.total} for a in attempts],
    })


@require_POST
@authenticated
def submit_quiz(request):
    try:
        data = body(request)
        try:
            quiz_id = UUID(data.get("quiz_id", ""))
        except (ValueError, TypeError, AttributeError):
            return error("not_found", "Quiz not found.", 404)
        quiz = Quiz.objects.select_related("course").filter(
            pk=quiz_id, course__owner=request.user
        ).first()
        if quiz is None:
            return error("not_found", "Quiz not found.", 404)
        answers = data.get("answers")
        if (not isinstance(answers, list) or not quiz.questions or len(answers) != len(quiz.questions)
                or any(type(a) is not int or a not in range(4) for a in answers)):
            raise ValueError("Submit one answer (0–3) per question.")
        correct = sum(answer == q["correct_index"] for answer, q in zip(answers, quiz.questions))
        evidence = {"created_evidence": 0, "affected_concepts": 0}
        # Linked corrective practice: this attempt re-practices one wrong
        # answer of an earlier attempt. The ratio threshold mirrors
        # views.CORRECTIVE_CORRECTED_RATIO (kept local to avoid a
        # premium↔views import cycle).
        corrective_for = None
        mistake_status = None
        with transaction.atomic():
            attempt, created = QuizAttempt.objects.get_or_create(
                quiz=quiz, user=request.user, defaults={
                    "answers": answers, "correct": correct, "total": len(answers),
                },
            )
            if created:
                award(request.user, f"quiz:{quiz.id}", 30 + round(correct / len(answers) * 20))
                evidence = record_quiz_evidence(
                    user=request.user, quiz=quiz, attempt=attempt, answers=answers, questions=quiz.questions,
                )
            else:
                # Idempotent backfill: re-derive evidence (no duplicate rows/XP)
                # so questions mapped by improved concept linking still count.
                evidence = record_quiz_evidence(
                    user=request.user, quiz=quiz, attempt=attempt, answers=attempt.answers, questions=quiz.questions,
                )
            if quiz.corrective_origin_attempt_id is not None:
                ratio = (attempt.correct / attempt.total) if attempt.total else 0.0
                mistake_status = "corrected" if ratio >= 0.75 else "in_progress"
                corrective_for = {
                    "attempt_id": str(quiz.corrective_origin_attempt_id),
                    "question_index": quiz.corrective_question_index,
                    "mistake_case_id": str(quiz.corrective_mistake_case_id) if quiz.corrective_mistake_case_id else None,
                }
                if created:
                    case = quiz.corrective_mistake_case \
                        or MistakeCase.objects.filter(
                            user=request.user,
                            originating_attempt_id=quiz.corrective_origin_attempt_id,
                            question_index=quiz.corrective_question_index,
                        ).order_by("-created_at").first()
                    if case is not None:
                        corrective_for["mistake_case_id"] = str(case.id)
                        MistakeObservation.objects.bulk_create([
                            MistakeObservation(
                                case=case, attempt=attempt, question_index=index,
                                selected_option=answer,
                                is_correct=answer == question.get("correct_index"),
                            )
                            for index, (answer, question) in enumerate(
                                zip(attempt.answers or [], quiz.questions or []))
                        ])
                        if mistake_status == "corrected" and not case.resolved:
                            case.resolved = True
                            case.verified_attempt = attempt
                            case.resolution = (
                                f"Corrected through corrective practice "
                                f"({attempt.correct}/{attempt.total})."
                            )
                            case.save(update_fields=[
                                "resolved", "verified_attempt", "resolution"])
        payload = {
            "attempt_id": str(attempt.id), "correct": attempt.correct, "total": attempt.total,
            "answers": attempt.answers, "questions": quiz.questions, "already_submitted": not created,
            "stats": statistics(request.user),
            "evidence": evidence,
        }
        if corrective_for is not None:
            payload["corrective_for"] = corrective_for
            payload["mistake_status"] = mistake_status
        return JsonResponse(payload)
    except (ValueError, TypeError) as exc:
        return error("invalid_input", str(exc))


@require_GET
@authenticated
def attempts(request):
    entries = QuizAttempt.objects.filter(user=request.user).select_related("quiz__course").order_by("-completed_at")
    return JsonResponse({"results": [{
        "id": str(a.id), "quiz_id": str(a.quiz_id), "course_id": str(a.quiz.course_id),
        "course_title": a.quiz.course.title,
        "correct": a.correct, "total": a.total, "answers": a.answers,
        "questions": a.quiz.questions, "completed_at": a.completed_at.isoformat(),
    } for a in entries]})


def _snippet(text, query):
    if not isinstance(text, str):
        return ""
    position = text.casefold().find(query.casefold())
    if position < 0:
        position = 0
    return ("…" if position > 45 else "") + text[max(position - 45, 0):position + 115] + (
        "…" if position + 115 < len(text) else ""
    )


@require_GET
@authenticated
def search(request):
    query = request.GET.get("q", "").strip()
    if not 2 <= len(query) <= 100:
        return error("invalid_input", "Search for 2–100 characters.")
    results = []
    courses_qs = Course.objects.filter(owner=request.user, analysis_state="ready").prefetch_related("quizzes")
    for course in courses_qs:
        fields = [("course", course.title)]
        fields.extend(("summary", course.analysis.get(key, "")) for key in ("summary",))
        fields.extend(("notes", f"{n.get('title', '')}: {n.get('detail', '')}")
                      for n in course.analysis.get("revision_notes", []) if isinstance(n, dict))
        for category, text in fields:
            if query.casefold() in text.casefold():
                results.append({
                    "type": category, "course_id": str(course.id), "title": course.title,
                    "snippet": _snippet(text, query),
                    "relevance": 4 if query.casefold() in course.title.casefold() else 2,
                })
        for quiz in course.quizzes.all():
            for question in quiz.questions:
                text = question.get("question", "") + " " + " ".join(question.get("options", []))
                if query.casefold() in text.casefold():
                    results.append({
                        "type": "quiz", "course_id": str(course.id), "quiz_id": str(quiz.id),
                        "title": course.title, "snippet": _snippet(question.get("question", ""), query), "relevance": 2,
                    })
    for message in TutorMessage.objects.filter(user=request.user).select_related("course"):
        text = message.question + " " + message.answer
        if query.casefold() in text.casefold():
            results.append({
                "type": "conversation", "course_id": str(message.course_id),
                "title": message.course.title, "snippet": _snippet(text, query), "relevance": 1,
            })
    results.sort(key=lambda r: -r["relevance"])
    return JsonResponse({"query": query, "results": results[:40]})
