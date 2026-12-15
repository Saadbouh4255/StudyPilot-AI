from django.urls import path

from studyai import premium, reports, views

urlpatterns = [
    path("v1/models", views.models_list),
    path("v1/models/", views.models_list),
    path("health", views.health),
    path("health/", views.health),
    path("api/health/", views.health_ping),
    path("api/status/", views.status),
    path("api/courses/analyze/", views.analyze),
    path("api/courses/<uuid:course_id>/status/", views.course_progress),
    path("api/courses/<uuid:course_id>/retry/", views.retry_course),
    path("api/courses/<uuid:course_id>/reanalyze/", views.reanalyze_course),
    path("api/quiz/generate/", views.quiz),
    path("api/quiz/generate/<uuid:job_id>/status/", views.quiz_job_status),
    path("api/quiz/generate/<uuid:job_id>/cancel/", views.quiz_job_cancel),
    path("api/quiz/generate/<uuid:job_id>/resume/", views.quiz_job_resume),
    path("api/quiz/generate/<uuid:job_id>/finalize/", views.quiz_job_finalize),
    path("api/quiz/corrective/", views.corrective_practice),
    path("api/quiz/explain/", views.explain),
    path("api/weaknesses/", views.weaknesses),
    path("api/study-plan/", views.study_plan),
    path("api/tutor/", views.tutor),
    path("api/tutor/stream/", views.tutor_stream),
    path("api/tutor/attachments/", views.tutor_attachments),
    path("api/tutor/attachments/<uuid:attachment_id>/", views.tutor_attachment_delete),
    path("api/follow-ups/", views.follow_ups),
    path("api/recommendations/", views.recommendations),
    path("api/auth/csrf/", premium.csrf),
    path("api/auth/register/", premium.register),
    path("api/auth/login/", premium.sign_in),
    path("api/auth/logout/", premium.sign_out),
    path("api/auth/me/", premium.me),
    path("api/onboarding/", premium.onboarding),
    path("api/courses/", premium.courses),
    path("api/conversations/", premium.conversations),
    path("api/dashboard/", premium.dashboard),
    path("api/quiz/submit/", premium.submit_quiz),
    path("api/quiz/results/", premium.attempts),
    path("api/knowledge-dna/", views.knowledge_dna),
    path("api/courses/<uuid:course_id>/knowledge-dna/", views.course_knowledge_dna),
    path("api/mistake-diagnosis/", views.mistake_diagnosis),
    path("api/mistake-detective/", views.mistake_detective),
    path("api/teach-back/", views.teach_back),
    path("api/teach-back/latest/", views.teach_back_latest),
    path("api/exam-rescue/", views.exam_rescue),
    path("api/offline-study-pack/", views.offline_study_pack),
    path("api/offline/sync/", views.offline_sync),
    path("api/search/", premium.search),
    path("api/export/", reports.export),
]

# Slash-optional variants: behind the Vercel rewrite (trailingSlash:false)
# requests arrive slashless; locally/directly they arrive with a slash.
# Both must match the same view without redirect loops.
from django.urls import URLPattern as _URLPattern

urlpatterns += [
    path(str(pattern.pattern).rstrip("/"), pattern.callback)
    for pattern in list(urlpatterns)
    if isinstance(pattern, _URLPattern) and str(pattern.pattern).endswith("/")
]
