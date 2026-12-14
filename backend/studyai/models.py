import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


def default_json_dict():
    return {}


def default_json_list():
    return []


def default_empty_string():
    return ""


# ---------------------------------------------------------------------------
# ADDITIVE MODELS — these extend the existing schema without modifying legacy tables.
# ---------------------------------------------------------------------------


class CourseConcept(models.Model):
    """A stable concept extracted from a course, with authenticated source references."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    course = models.ForeignKey(
        "Course", on_delete=models.CASCADE, related_name="concepts",
        null=False,
    )
    source_version = models.CharField(
        max_length=64, help_text="content_hash at extraction time; prevents retroactive changes."
    )
    stable_key = models.CharField(
        max_length=128, help_text="short human-readable or hash-derived key; unique per (course, source_version)."
    )
    title = models.CharField(max_length=200)
    detail = models.TextField(blank=True)
    source_quote = models.TextField(blank=True)  # contiguous excerpt from Course.content
    extraction_prompt_version = models.CharField(
        max_length=64, default="unknown", blank=True,
    )
    extraction_timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["course", "source_version", "stable_key"],
                name="uq_course_concept_key",
            )
        ]
        indexes = [
            models.Index(fields=["course", "stable_key"]),
        ]

    def __str__(self) -> str:
        return f"{self.title} (course {self.course_id})"


class ConceptRelation(models.Model):
    """A directed prerequisite / supporting relationship between two concepts."""
    SOURCE = "supporting"
    PREREQ = "prerequisite"

    RELATION_CHOICES = [
        (PREREQ, "Prerequisite"),
        (SOURCE, "Supporting"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    from_concept = models.ForeignKey(
        CourseConcept, on_delete=models.CASCADE,
        related_name="outgoing_relations",
    )
    to_concept = models.ForeignKey(
        CourseConcept, on_delete=models.CASCADE,
        related_name="incoming_relations",
    )
    relation_type = models.CharField(
        max_length=20, choices=RELATION_CHOICES, default=PREREQ,
    )
    supporting_source_quotes = models.JSONField(
        default=list, blank=True,
        help_text="Quotes from course content that support this relationship.",
    )
    status = models.CharField(
        max_length=20, default="proposed",
        help_text="proposed | supported | rejected",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["from_concept", "to_concept", "relation_type"],
                name="uq_concept_relation_directed",
            ),
            models.CheckConstraint(
                check=~models.Q(from_concept=models.F("to_concept")),
                name="no_self_prerequisite",
            ),
        ]
        indexes = [
            models.Index(fields=["from_concept", "relation_type"]),
            models.Index(fields=["to_concept", "relation_type"]),
        ]

    def clean(self):
        # Reject cycles of length 2 in the active graph (future-proof against longer cycles via app logic).
        from .models import ConceptRelation
        exists = ConceptRelation.objects.filter(
            models.Q(from_concept=self.to_concept, to_concept=self.from_concept,
                     relation_type=self.relation_type)
        ).exists()
        if exists:
            raise ValidationError("Prerequisite cycle detected.")


class QuestionConcept(models.Model):
    """Links a quiz question to its primary and supporting course concepts."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    quiz = models.ForeignKey("Quiz", on_delete=models.CASCADE, related_name="question_concepts")
    question_index = models.PositiveSmallIntegerField()
    primary_concept = models.ForeignKey(
        CourseConcept, on_delete=models.SET_NULL, null=True,
        related_name="primary_questions",
    )
    supporting_concepts = models.ManyToManyField(
        CourseConcept, blank=True, related_name="supporting_questions",
    )
    question_hash = models.CharField(max_length=64, help_text="hash of the question text for change detection.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["quiz", "question_index"],
                name="uq_question_concept_per_item",
            ),
        ]
        indexes = [
            models.Index(fields=["quiz", "primary_concept"]),
        ]


class LearningEvidence(models.Model):
    """Immutable server-graded evidence for a question-against-concept assessment."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="learning_evidence",
    )
    concept = models.ForeignKey(
        CourseConcept, on_delete=models.CASCADE, related_name="evidence",
    )
    attempt = models.ForeignKey(
        "QuizAttempt", on_delete=models.CASCADE, null=True, blank=True,
        related_name="evidence_items",
    )
    question_index = models.PositiveSmallIntegerField()
    outcome = models.CharField(
        max_length=30, choices=[
            ("correct", "Correct"),
            ("incorrect", "Incorrect"),
            ("partial", "Partial"),
        ],
        default="incorrect",
    )
    observed_at = models.DateTimeField(auto_now_add=True)
    evidence_conditions = models.TextField(
        blank=True, help_text="e.g. 'first attempt', 'reattempt after retry', 'offline practice'."
    )
    algorithm_version = models.CharField(
        max_length=32, default="evidence-policy-v1.0",
    )

    class Meta:
        indexes = [
            models.Index(fields=["user", "concept"]),
            models.Index(fields=["user", "concept", "outcome"]),
        ]
        ordering = ["-observed_at"]


class ConceptMastery(models.Model):
    """Derived projection of mastery for a user/concept pair; versioned for history."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mastery_records",
    )
    concept = models.ForeignKey(
        CourseConcept, on_delete=models.CASCADE, related_name="mastery_records",
    )
    evidence_count = models.PositiveSmallIntegerField(default=0)
    observed_correct = models.PositiveSmallIntegerField(default=0)
    category = models.CharField(
        max_length=30, default="unassessed",
        help_text="unassessed | limited | needs_practice | developing | consistent_recent_practice",
    )
    evidence_version = models.CharField(
        max_length=32, default="evidence-policy-v1.0",
    )
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "concept", "evidence_version"],
                name="uq_mastery_per_user_concept_version",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "category"]),
        ]


class MasterySnapshot(models.Model):
    """Frozen snapshot of mastery state at a point in time; never modified after creation."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mastery_snapshots",
    )
    concept = models.ForeignKey(
        CourseConcept, on_delete=models.CASCADE, related_name="snapshot_records",
    )
    evidence_count = models.PositiveSmallIntegerField()
    observed_correct = models.PositiveSmallIntegerField()
    category = models.CharField(max_length=30)
    algorithm_version = models.CharField(max_length=32)
    snapshot_of = models.DateTimeField()  # the date this snapshot was taken
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "concept"]),
        ]


class FeatureJob(models.Model):
    """Tracks bounded background jobs for feature enrichment (concepts, mistakes, plans)."""
    STATUS_CHOICES = [
        ("queued", "Queued"),
        ("processing", "Processing"),
        ("completed", "Completed"),
        ("failed", "Failed"),
        ("cancelled", "Cancelled"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="feature_jobs",
    )
    kind = models.CharField(max_length=40, help_text="e.g. 'knowledge_dna', 'mistake_diagnosis', 'exam_rescue', 'offline_sync'")
    input_reference = models.CharField(
        max_length=255, help_text="e.g. course UUID, attempt UUID, pack UUID — used for deduplication.",
    )
    input_version = models.CharField(max_length=64, default="", help_text="hash or version of the input data.")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="queued")
    progress = models.PositiveSmallIntegerField(default=0, help_text="0-100 percent.")
    error = models.TextField(blank=True)
    result_ref = models.CharField(
        max_length=255, blank=True, help_text="reference to stored result (e.g. concept ID, plan ID)."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "kind", "input_reference", "input_version"],
                name="uq_feature_job_dedup",
            ),
        ]
        indexes = [
            models.Index(fields=["owner", "status"]),
            models.Index(fields=["kind", "status"]),
        ]


class MistakeCase(models.Model):
    """A diagnosed misconception case linked to a specific attempt and concept."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mistake_cases",
    )
    concept = models.ForeignKey(
        CourseConcept, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="mistake_cases",
    )
    originating_attempt = models.ForeignKey(
        "QuizAttempt", on_delete=models.CASCADE, null=True, blank=True,
        related_name="mistake_origin",
    )
    question_index = models.PositiveSmallIntegerField(null=True, blank=True)
    hypothesis = models.TextField(blank=True, help_text="Possible misconception hypothesis.")
    confidence = models.CharField(
        max_length=20, default="low",
        choices=[["low", "Low"], ["medium", "Medium"], ["high", "High"]],
    )
    supporting_quotes = models.JSONField(default=list, blank=True)
    observed_at = models.DateTimeField(auto_now_add=True)
    resolved = models.BooleanField(default=False)
    resolution = models.TextField(blank=True, help_text="How the mistake was resolved or verified.")
    verified_attempt = models.ForeignKey(
        "QuizAttempt", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="mistake_verified_by",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "concept", "resolved"]),
        ]


class MistakeObservation(models.Model):
    """A recorded observation linked to a MistakeCase; supports repeated-error history."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(
        MistakeCase, on_delete=models.CASCADE, related_name="observations",
    )
    attempt = models.ForeignKey(
        "QuizAttempt", on_delete=models.CASCADE, null=True, blank=True,
    )
    question_index = models.PositiveSmallIntegerField(null=True, blank=True)
    selected_option = models.IntegerField(null=True, blank=True)
    is_correct = models.BooleanField(null=True, blank=True)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["case", "attempt"]),
        ]


class TeachBackSession(models.Model):
    """A bounded Teach Back session; normal TutorMessage records remain untouched."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="teach_back_sessions",
    )
    course = models.ForeignKey(
        "Course", on_delete=models.CASCADE, null=True, blank=True, related_name="teach_back_sessions",
    )
    concept = models.ForeignKey(
        "CourseConcept", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="teach_back_sessions",
    )
    language = models.CharField(max_length=2, default="en")
    state = models.CharField(
        max_length=30, default="active",
        choices=[["active", "Active"], ["paused", "Paused"], ["completed", "Completed"], ["aborted", "Aborted"]],
    )
    turn_count = models.PositiveSmallIntegerField(default=0)
    evaluation = models.TextField(
        blank=True, help_text="Provisional grounded feedback from AI evaluation.",
    )
    verification_quiz = models.ForeignKey(
        "Quiz", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="teach_back_verifications",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "concept", "state"]),
        ]


class TeachBackTurn(models.Model):
    """An individual turn within a TeachBackSession; keeps history immutable."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        TeachBackSession, on_delete=models.CASCADE, related_name="turn_records",
    )
    turn_number = models.PositiveSmallIntegerField()
    role = models.CharField(max_length=10, choices=[["student", "Student"], ["ai", "AI"]], default="student")
    content = models.TextField()
    source_quotes = models.JSONField(default=list, blank=True, help_text="Quotes from course content referenced in this turn.")
    # AI turns only: the feedback/follow-up given that turn, so later turns
    # can be reminded of earlier corrections (continuity across turns).
    feedback = models.TextField(blank=True, default="")
    follow_up_question = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["session", "turn_number"]),
        ]
        ordering = ["turn_number"]


class ExamPlan(models.Model):
    """A deterministic exam revision plan with a deadline and budget."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="exam_plans",
    )
    title = models.CharField(max_length=200, default="Exam revision plan")
    exam_at = models.DateTimeField(help_text="Exam date/time in UTC; timezone name stored separately if needed.")
    timezone = models.CharField(max_length=50, default="UTC", help_text="IANA timezone name, e.g. 'America/New_York'.")
    available_minutes = models.PositiveIntegerField(help_text="Total confirmed available study minutes.")
    selected_courses = models.ManyToManyField("Course", blank=True, related_name="exam_plans")
    user_priorities = models.JSONField(
        default=list, blank=True,
        help_text="User-selected topic priorities, stored as [ { concept, priority } ].",
    )
    evidence_version = models.CharField(max_length=32, default="evidence-policy-v1.0")
    status = models.CharField(
        max_length=30, default="active",
        choices=[["active", "Active"], ["completed", "Completed"], ["expired", "Expired"], ["adapted", "Adapted"]],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    adapted_from = models.UUIDField(null=True, blank=True, help_text="If the plan was adapted, the previous plan UUID.")

    class Meta:
        indexes = [
            models.Index(fields=["owner", "status"]),
            models.Index(fields=["exam_at"]),
        ]


class ExamPlanTask(models.Model):
    """An individual revision task within an ExamPlan."""
    TYPES = [
        ("review", "Review / re-read"),
        ("quiz", "Targeted quiz"),
        ("teach_back", "Teach Back session"),
        ("rest", "Break / rest"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.ForeignKey("ExamPlan", on_delete=models.CASCADE, related_name="tasks")
    course = models.ForeignKey("Course", on_delete=models.SET_NULL, null=True, blank=True)
    concept = models.ForeignKey(
        CourseConcept, on_delete=models.SET_NULL, null=True, blank=True,
    )
    task_type = models.CharField(max_length=20, choices=TYPES)
    duration_minutes = models.PositiveIntegerField(default=30, help_text="Planned duration; may be 0 for break tasks.")
    status = models.CharField(max_length=30, default="pending", choices=[["pending", "Pending"], ["in_progress", "In Progress"], ["completed", "Completed"], ["skipped", "Skipped"]])
    linked_quiz = models.ForeignKey(
        "Quiz", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="exam_plan_tasks",
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["plan", "status"]),
            models.Index(fields=["plan", "task_type"]),
        ]


class OfflinePack(models.Model):
    """A user-owned pack of saved materials for offline access."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="offline_packs",
    )
    manifest_version = models.CharField(max_length=32, default="offline-policy-v1.0")
    source_hash = models.CharField(max_length=64, help_text="Hash of the pack configuration; changes invalidate cached local data.")
    selected_material_types = models.JSONField(
        default=list, blank=True,
        help_text="e.g. ['summary', 'notes', 'quiz', 'concepts', 'mistakes', 'plan'].",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True, help_text="Optional expiry; after which the local pack is considered stale.")
    revoked = models.BooleanField(default=False, help_text="Set when the owner explicitly revokes the pack.")

    class Meta:
        indexes = [
            models.Index(fields=["owner", "revoked"]),
        ]


class OfflineAttemptReceipt(models.Model):
    """Records an offline practice attempt for later authenticated sync; never trusted as authoritative."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pack = models.ForeignKey("OfflinePack", on_delete=models.CASCADE, related_name="attempt_receipts")
    client_attempt_id = models.UUIDField(help_text="UUID generated by the client; used for idempotent sync.")
    quiz = models.ForeignKey("Quiz", on_delete=models.CASCADE, null=True, blank=True)
    quiz_version = models.CharField(max_length=32, default="", help_text="Quiz version string at the time of the offline attempt.")
    answers = models.JSONField(default=list, help_text="Student's selected answer indices, per question.")
    completed_at = models.DateTimeField(
        help_text="Client-side completion timestamp.",
    )
    payload_hash = models.CharField(max_length=64, help_text="SHA-256 of the serialized answers+quiz_version; used for conflict detection.")
    sync_status = models.CharField(
        max_length=30, default="pending",
        choices=[["pending", "Pending"], ["synced", "Synced"], ["conflict", "Conflict"], ["duplicate", "Duplicate"], ["expired", "Expired"]],
    )
    synced_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["pack", "client_attempt_id"],
                name="uq_offline_attempt_dedup",
            ),
        ]
        indexes = [
            models.Index(fields=["pack", "sync_status"]),
        ]


# ---------------------------------------------------------------------------
# End of additive models.
# Everything above this line is safe to add/migrate without modifying the existing
# Course / Quiz / QuizAttempt / StudentProfile / TutorMessage / LearningActivity tables.
# ---------------------------------------------------------------------------


class Course(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, related_name="courses")
    title = models.CharField(max_length=180, default="Untitled course")
    content_hash = models.CharField(max_length=64, blank=True)
    content = models.TextField()
    analysis = models.JSONField(default=dict)
    language = models.CharField(max_length=2, default="en")
    analysis_state = models.CharField(max_length=12, default="ready")
    analysis_progress = models.PositiveIntegerField(default=1)
    analysis_total = models.PositiveIntegerField(default=1)
    analysis_chunk_chars = models.PositiveSmallIntegerField(default=4000)
    analysis_parts = models.JSONField(default=list)
    analysis_retry_at = models.DateTimeField(default=timezone.now)
    analysis_retry_count = models.PositiveSmallIntegerField(default=0)
    analysis_error = models.CharField(max_length=250, blank=True)
    # Stable machine-readable failure code (see document_extraction codes);
    # the frontend localizes it, raw exception text stays in server logs.
    analysis_error_code = models.CharField(max_length=64, blank=True, default="")
    # Input format that produced ``content`` (pdf, docx, pptx, xlsx, odt,
    # ods, odp, txt, markdown, csv, image); drives citation unit labels.
    source_format = models.CharField(max_length=16, default="pdf")
    # Background-extraction pipeline: uploaded PDF/image kept on disk until
    # its text is extracted by the worker (content stays empty until then).
    source_pdf_path = models.CharField(max_length=255, blank=True, default="")
    source_file_hash = models.CharField(max_length=64, blank=True, db_index=True)
    # Per-page extraction checkpoint (index-aligned list, null = pending).
    # Persisted by the worker as each page finishes so a container restart
    # resumes extraction instead of redoing OCR from page 0.
    extraction_parts = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["owner", "content_hash"],
            condition=Q(owner__isnull=False) & ~Q(content_hash=""),
            name="one_course_per_student_source",
        )]


class StudentProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    goals = models.TextField(blank=True)
    language = models.CharField(max_length=2, default="en")
    subjects = models.JSONField(default=list)
    study_minutes = models.PositiveSmallIntegerField(default=30)
    onboarded = models.BooleanField(default=False)


class Quiz(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="quizzes")
    questions = models.JSONField()
    # Corrective-practice provenance: quiz generated to re-practice one
    # specific wrong answer of an original attempt. All null for regular
    # quizzes (and legacy unlinked corrective quizzes).
    corrective_origin_attempt = models.ForeignKey(
        "QuizAttempt", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="corrective_quizzes",
    )
    corrective_question_index = models.PositiveSmallIntegerField(null=True, blank=True)
    corrective_mistake_case = models.ForeignKey(
        "MistakeCase", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="corrective_quizzes",
    )
    created_at = models.DateTimeField(auto_now_add=True)


class QuizAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="attempts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    answers = models.JSONField()
    correct = models.PositiveSmallIntegerField()
    total = models.PositiveSmallIntegerField()
    completed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["quiz", "user"], name="one_attempt_per_student_quiz")]


class QuizGenerationJob(models.Model):
    """Background, batched quiz generation with visible progress.

    Generated questions are appended batch by batch (persisted after each
    validated batch) so progress is resumable and other features keep running.
    On completion exactly ``requested_count`` unique questions become a Quiz.
    """

    STATUSES = (
        ("queued", "Queued"), ("processing", "Processing"),
        ("ready", "Ready"), ("failed", "Failed"), ("cancelled", "Cancelled"),
    )
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="quiz_generation_jobs")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_generation_jobs")
    status = models.CharField(max_length=16, choices=STATUSES, default="queued")
    requested_count = models.PositiveSmallIntegerField()
    generated_count = models.PositiveSmallIntegerField(default=0)
    smart = models.BooleanField(default=False)
    difficulty = models.CharField(max_length=16, default="mixed")
    coverage = models.CharField(max_length=24, default="entire_course")
    concepts = models.JSONField(default=list, blank=True)
    details = models.TextField(blank=True, default="")
    language = models.CharField(max_length=8, default="en")
    questions = models.JSONField(default=list, blank=True)
    quiz = models.OneToOneField(Quiz, on_delete=models.SET_NULL, null=True, blank=True, related_name="generation_job")
    error = models.TextField(blank=True, default="")
    retry_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class AiQuotaState(models.Model):
    """Shared Groq quota snapshot per model scope, persisted in the database
    so the web process, background workers, and restarts all see one state.

    ``scope`` is the model name (Groq limits are scoped per organization and
    model; all current keys belong to one organization). Values mirror the
    provider's ``x-ratelimit-*`` headers; reservations use single conditional
    UPDATEs so concurrent processes cannot overspend the tracked budget.
    """

    scope = models.CharField(max_length=128, unique=True, db_index=True)
    remaining_tokens = models.IntegerField(null=True, blank=True)
    remaining_requests = models.IntegerField(null=True, blank=True)
    limit_tokens = models.IntegerField(null=True, blank=True)
    limit_requests = models.IntegerField(null=True, blank=True)
    reset_tokens_at = models.DateTimeField(null=True, blank=True)
    reset_requests_at = models.DateTimeField(null=True, blank=True)
    deferred_since = models.DateTimeField(null=True, blank=True)
    provider_retry_at = models.DateTimeField(null=True, blank=True)
    provider_limit_kind = models.CharField(max_length=16, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"AiQuotaState({self.scope}, tokens={self.remaining_tokens}/{self.limit_tokens})"


class RecommendationCache(models.Model):
    """Latest generated recommendations per student/course/learning-state.

    The fingerprint covers attempts, mastery evidence, course analysis and
    profile settings, so cached items are reused only while the inputs that
    produced them remain unchanged.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recommendation_caches")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="recommendation_caches")
    fingerprint = models.CharField(max_length=64, db_index=True)
    kind = models.CharField(max_length=24, default="recommendations", db_index=True)
    items = models.JSONField(default=list, blank=True)
    language = models.CharField(max_length=2, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "course", "fingerprint", "kind"], name="uniq_progress_cache"),
        ]


class TutorMessage(models.Model):
    course = models.ForeignKey(
        Course, on_delete=models.CASCADE, related_name="messages", null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    question = models.TextField()
    answer = models.TextField()
    source_quote = models.TextField(blank=True, default="")
    sources = models.JSONField(default=list, blank=True)
    basis = models.CharField(max_length=16, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)


class TutorAttachment(models.Model):
    """A document a student attached directly in AI Tutor. Its extracted
    text is searched alongside the course library by the global tutor;
    extraction happens on upload (no analysis/provider call)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tutor_attachments")
    title = models.CharField(max_length=180, default="Attachment")
    content = models.TextField()
    source_format = models.CharField(max_length=16, default="txt")
    created_at = models.DateTimeField(auto_now_add=True)


class LearningActivity(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="activities")
    event_key = models.CharField(max_length=100, unique=True)
    xp = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
