from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from workflows.models import AgentExecution, ApprovalStatus, ExecutionStatus


@transaction.atomic
def record_approval(execution_id: int, reviewer, decision: str, comment: str) -> AgentExecution:
    """Store the reviewer decision; the worker resumes the interrupted LangGraph thread."""
    execution = AgentExecution.objects.select_for_update().get(pk=execution_id)
    if (
        execution.status != ExecutionStatus.AWAITING_APPROVAL
        or execution.approval_status != ApprovalStatus.PENDING
    ):
        raise ValidationError("This execution is not awaiting an approval decision.")
    execution.approval_status = (
        ApprovalStatus.APPROVED if decision == "APPROVE" else ApprovalStatus.REJECTED
    )
    execution.approved_by = reviewer
    execution.approval_comment = comment
    execution.decided_at = timezone.now()
    execution.status = ExecutionStatus.RESUME_REQUESTED
    execution.save()
    return execution
