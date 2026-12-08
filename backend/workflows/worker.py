"""Database-backed worker that drives LangGraph threads (no Celery/Redis)."""

from __future__ import annotations

import logging
import os
import socket

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from agent.llm import question_generator_from_env
from agent.mcp_client import McpToolClient, http_session_factory
from agent.runner import resume_thread, start_thread
from agent.state import AgentContext
from submissions.models import RunStatus, SubmissionStatus
from submissions.repository_fetcher import load_submission_archive
from workflows.models import AgentExecution, ApprovalStatus, ExecutionStatus
from workflows.persistence import finalize, record_events

log = logging.getLogger("tuniskill.worker")
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"


def default_context() -> AgentContext:
    token = os.environ.get("MCP_AUTH_TOKEN", "").strip() or None
    return AgentContext(
        tools=McpToolClient(
            http_session_factory(settings.MCP_SERVER_URL, auth_token=token), "streamable-http"
        ),
        questions=question_generator_from_env(),
        archive_loader=load_submission_archive,
    )


def claim_next() -> AgentExecution | None:
    with transaction.atomic():
        execution = (
            AgentExecution.objects.select_for_update(skip_locked=True)
            .filter(status__in=[ExecutionStatus.QUEUED, ExecutionStatus.RESUME_REQUESTED])
            .order_by("updated_at")
            .first()
        )
        if execution is None:
            return None
        execution.locked_by = WORKER_ID
        execution.status = ExecutionStatus.RUNNING
        execution.save(update_fields=["locked_by", "status", "updated_at"])
        return execution


def process(execution: AgentExecution, context: AgentContext | None = None) -> AgentExecution:
    context = context or default_context()
    resuming = execution.status == ExecutionStatus.RESUME_REQUESTED or (
        execution.approval_status in (ApprovalStatus.APPROVED, ApprovalStatus.REJECTED)
    )
    execution.status = ExecutionStatus.RUNNING
    execution.llm_provider = context.questions.provider
    execution.save(update_fields=["status", "llm_provider", "updated_at"])
    run = execution.evaluation_run
    submission = execution.submission
    if not resuming:
        run.status, run.started_at = RunStatus.RUNNING, timezone.now()
        run.save(update_fields=["status", "started_at"])
        submission.status = SubmissionStatus.PROCESSING
        submission.save(update_fields=["status", "updated_at"])

    def on_update(node: str, update: dict) -> None:
        record_events(execution, node, update if isinstance(update, dict) else {})

    try:
        if resuming:
            decision = {
                "decision": "APPROVE"
                if execution.approval_status == ApprovalStatus.APPROVED
                else "REJECT",
                "reviewer_ref": f"reviewer-{execution.approved_by_id}",
                "comment": execution.approval_comment,
            }
            result = resume_thread(
                settings.DATABASE_URL, str(execution.thread_id), decision, context, on_update
            )
        else:
            inputs = {
                "submission_id": str(submission.public_id),
                "student_did": submission.student.did,
            }
            result = start_thread(
                settings.DATABASE_URL, str(execution.thread_id), inputs, context, on_update
            )
        finalize(execution, result)
    except Exception as exc:  # noqa: BLE001 - recorded on the execution for operators
        log.exception("execution %s failed", execution.pk)
        execution.status = ExecutionStatus.FAILED
        execution.error = f"{type(exc).__name__}: {exc}"[:2000]
        execution.save(update_fields=["status", "error", "updated_at"])
        submission.status = SubmissionStatus.FAILED
        submission.save(update_fields=["status", "updated_at"])
        if run.status != RunStatus.COMPLETED:
            run.status, run.error, run.finished_at = (
                RunStatus.FAILED,
                execution.error,
                timezone.now(),
            )
            run.save(update_fields=["status", "error", "finished_at"])
    execution.refresh_from_db()
    return execution
