from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max

from accounts.models import StudentProfile
from submissions.models import EvaluationRun, ProjectSubmission, SourceType, SubmissionStatus
from submissions.validators import inspect_archive
from workflows.models import AgentExecution, ExecutionStatus


@transaction.atomic
def create_submission(
    student: StudentProfile,
    *,
    title: str,
    repository_url: str = "",
    git_ref: str = "",
    archive_bytes: bytes | None = None,
) -> ProjectSubmission:
    if archive_bytes is not None:
        sha = inspect_archive(archive_bytes)
        submission = ProjectSubmission(
            student=student, title=title, source_type=SourceType.ZIP, archive_sha256=sha
        )
        submission.archive.save(
            f"{submission.public_id}.zip", ContentFile(archive_bytes), save=False
        )
        submission.save()
    else:
        submission = ProjectSubmission.objects.create(
            student=student,
            title=title,
            source_type=SourceType.GIT,
            repository_url=repository_url,
            git_ref=git_ref,
        )
    enqueue_evaluation(submission)
    return submission


@transaction.atomic
def enqueue_evaluation(submission: ProjectSubmission) -> AgentExecution:
    """Create a new evaluation attempt and queue its agent execution for the worker."""
    last = submission.evaluation_runs.aggregate(m=Max("attempt"))["m"] or 0
    run = EvaluationRun.objects.create(submission=submission, attempt=last + 1)
    submission.status = SubmissionStatus.QUEUED
    submission.save(update_fields=["status", "updated_at"])
    return AgentExecution.objects.create(
        submission=submission, evaluation_run=run, status=ExecutionStatus.QUEUED
    )
