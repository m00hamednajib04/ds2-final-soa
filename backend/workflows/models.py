import uuid

from django.conf import settings
from django.db import models


class ExecutionStatus(models.TextChoices):
    QUEUED = "QUEUED", "Queued"
    RUNNING = "RUNNING", "Running"
    AWAITING_APPROVAL = "AWAITING_APPROVAL", "Awaiting approval"
    RESUME_REQUESTED = "RESUME_REQUESTED", "Resume requested"
    COMPLETED = "COMPLETED", "Completed"
    FAILED = "FAILED", "Failed"


class ApprovalStatus(models.TextChoices):
    NOT_REQUIRED = "NOT_REQUIRED", "Not required"
    PENDING = "PENDING", "Pending"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"


class AgentExecution(models.Model):
    """One LangGraph thread evaluating one submission (state checkpointed in PostgreSQL)."""

    thread_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    submission = models.ForeignKey(
        "submissions.ProjectSubmission", on_delete=models.CASCADE, related_name="executions"
    )
    evaluation_run = models.OneToOneField(
        "submissions.EvaluationRun", on_delete=models.CASCADE, related_name="execution"
    )
    status = models.CharField(
        max_length=20, choices=ExecutionStatus.choices, default=ExecutionStatus.QUEUED
    )
    current_node = models.CharField(max_length=60, blank=True)
    llm_provider = models.CharField(max_length=20, blank=True)
    approval_status = models.CharField(
        max_length=14, choices=ApprovalStatus.choices, default=ApprovalStatus.NOT_REQUIRED
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approvals",
    )
    approval_comment = models.TextField(blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    final_report = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    locked_by = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"], name="execution_status_idx")]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(approval_status__in=["APPROVED", "REJECTED"])
                | models.Q(approved_by__isnull=False, decided_at__isnull=False),
                name="decision_has_reviewer",
            )
        ]

    def __str__(self) -> str:
        return f"execution {self.pk} ({self.status})"


class AgentTraceEvent(models.Model):
    execution = models.ForeignKey(AgentExecution, on_delete=models.CASCADE, related_name="events")
    seq = models.PositiveIntegerField()
    node = models.CharField(max_length=60)
    event_type = models.CharField(max_length=30)
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["execution", "seq"]
        constraints = [
            models.UniqueConstraint(fields=["execution", "seq"], name="uniq_execution_seq")
        ]

    def __str__(self) -> str:
        return f"{self.execution_id}#{self.seq} {self.node}:{self.event_type}"


class QuestionSource(models.TextChoices):
    LLM = "LLM", "LLM generated"
    FALLBACK = "FALLBACK", "Deterministic fallback"


class DefenseQuestion(models.Model):
    execution = models.ForeignKey(
        AgentExecution, on_delete=models.CASCADE, related_name="defense_questions"
    )
    order = models.PositiveSmallIntegerField()
    competency = models.ForeignKey(
        "competencies.Competency", null=True, blank=True, on_delete=models.SET_NULL
    )
    question = models.TextField()
    rationale = models.TextField(blank=True)
    evidence_ref = models.CharField(max_length=200, blank=True)
    source = models.CharField(max_length=10, choices=QuestionSource.choices)

    class Meta:
        ordering = ["execution", "order"]
        constraints = [
            models.UniqueConstraint(fields=["execution", "order"], name="uniq_question_order")
        ]

    def __str__(self) -> str:
        return f"Q{self.order}: {self.question[:40]}"
