import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accounts.models import StudentProfile


class SourceType(models.TextChoices):
    GIT = "GIT", "Git repository URL"
    ZIP = "ZIP", "ZIP archive upload"


class SubmissionStatus(models.TextChoices):
    QUEUED = "QUEUED", "Queued"
    PROCESSING = "PROCESSING", "Processing"
    AWAITING_APPROVAL = "AWAITING_APPROVAL", "Awaiting reviewer approval"
    COMPLETED = "COMPLETED", "Completed"
    FAILED = "FAILED", "Failed"


def archive_upload_to(instance: "ProjectSubmission", filename: str) -> str:
    return f"submissions/{instance.public_id}.zip"


class ProjectSubmission(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    student = models.ForeignKey(
        StudentProfile, on_delete=models.CASCADE, related_name="submissions"
    )
    title = models.CharField(max_length=160)
    source_type = models.CharField(max_length=3, choices=SourceType.choices)
    repository_url = models.URLField(max_length=300, blank=True)
    git_ref = models.CharField(max_length=100, blank=True)
    archive = models.FileField(upload_to=archive_upload_to, blank=True)
    archive_sha256 = models.CharField(max_length=64, blank=True)
    status = models.CharField(
        max_length=20, choices=SubmissionStatus.choices, default=SubmissionStatus.QUEUED
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["student", "-created_at"], name="submission_student_idx"),
            models.Index(fields=["status"], name="submission_status_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(source_type="GIT") & ~models.Q(repository_url="")
                    | models.Q(source_type="ZIP") & ~models.Q(archive="")
                ),
                name="submission_source_matches_type",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.public_id})"


class RunStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    RUNNING = "RUNNING", "Running"
    COMPLETED = "COMPLETED", "Completed"
    FAILED = "FAILED", "Failed"


class EvaluationRun(models.Model):
    submission = models.ForeignKey(
        ProjectSubmission, on_delete=models.CASCADE, related_name="evaluation_runs"
    )
    attempt = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=10, choices=RunStatus.choices, default=RunStatus.PENDING)
    evaluator_job_id = models.CharField(max_length=64, blank=True)
    analyzer_version = models.CharField(max_length=16, blank=True)
    taxonomy_version = models.CharField(max_length=16, blank=True)
    dataset_version = models.CharField(max_length=16, blank=True)
    archive_sha256 = models.CharField(max_length=64, blank=True)
    report_digest = models.CharField(max_length=64, blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    test_summary = models.JSONField(default=dict, blank=True)
    report = models.JSONField(default=dict, blank=True)
    anomaly = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"], name="run_status_idx")]
        constraints = [
            models.UniqueConstraint(fields=["submission", "attempt"], name="uniq_run_attempt"),
            models.CheckConstraint(
                condition=models.Q(finished_at__isnull=True)
                | models.Q(started_at__isnull=False, finished_at__gte=models.F("started_at")),
                name="run_finished_after_started",
            ),
        ]

    def __str__(self) -> str:
        return f"run {self.pk} attempt {self.attempt} ({self.status})"


class FindingCategory(models.TextChoices):
    ARCHITECTURE = "ARCHITECTURE", "Architecture"
    SECURITY = "SECURITY", "Security"
    TESTING = "TESTING", "Testing"
    COMPLEXITY = "COMPLEXITY", "Complexity"
    SYNTAX = "SYNTAX", "Syntax"


class Severity(models.TextChoices):
    INFO = "INFO", "Info"
    LOW = "LOW", "Low"
    MEDIUM = "MEDIUM", "Medium"
    HIGH = "HIGH", "High"


class ArchitectureFinding(models.Model):
    evaluation_run = models.ForeignKey(
        EvaluationRun, on_delete=models.CASCADE, related_name="findings"
    )
    rule_id = models.CharField(max_length=16)
    category = models.CharField(max_length=12, choices=FindingCategory.choices)
    severity = models.CharField(max_length=6, choices=Severity.choices)
    file_path = models.CharField(max_length=300)
    line = models.PositiveIntegerField(default=0)
    description = models.TextField()
    evidence = models.TextField(blank=True)
    remediation = models.TextField(blank=True)

    class Meta:
        ordering = ["file_path", "line", "rule_id"]
        indexes = [
            models.Index(fields=["evaluation_run", "severity"], name="finding_run_sev_idx"),
            models.Index(fields=["rule_id"], name="finding_rule_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.rule_id} {self.file_path}:{self.line}"


class MentorFeedback(models.Model):
    evaluation_run = models.ForeignKey(
        EvaluationRun, on_delete=models.CASCADE, related_name="feedback"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="feedback_given"
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5), name="feedback_rating_1_5"
            )
        ]

    def __str__(self) -> str:
        return f"feedback {self.pk} ({self.rating}/5)"
