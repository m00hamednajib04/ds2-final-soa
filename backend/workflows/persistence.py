"""Persist LangGraph updates and results into the Track 06 domain models."""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from competencies.models import (
    Competency,
    CompetencyAssessment,
    JobAlignment,
    JobMarketProfile,
    SkillGap,
)
from credentials.models import BlockchainReceipt, VerifiableCredential
from submissions.models import (
    ArchitectureFinding,
    RunStatus,
    SubmissionStatus,
)
from workflows.models import (
    AgentExecution,
    AgentTraceEvent,
    ApprovalStatus,
    DefenseQuestion,
    ExecutionStatus,
)
from workflows.webhooks import notify

TERMINAL = {
    "COMPLETED": (ExecutionStatus.COMPLETED, SubmissionStatus.COMPLETED),
    "NOT_ELIGIBLE": (ExecutionStatus.COMPLETED, SubmissionStatus.COMPLETED),
    "REJECTED": (ExecutionStatus.COMPLETED, SubmissionStatus.COMPLETED),
    "FAILED": (ExecutionStatus.FAILED, SubmissionStatus.FAILED),
}


def record_events(execution: AgentExecution, node: str, update: dict) -> None:
    """Store trace and MCP-call entries produced by one node update (streamed to SSE)."""
    seq = (execution.events.aggregate(m=Max("seq"))["m"] or 0) + 1
    rows = []
    for entry in (update or {}).get("trace", []):
        rows.append(
            AgentTraceEvent(
                execution=execution, seq=seq, node=node, event_type="node", payload=entry
            )
        )
        seq += 1
    for call in (update or {}).get("mcp_calls", []):
        rows.append(
            AgentTraceEvent(
                execution=execution, seq=seq, node=node, event_type="mcp_call", payload=call
            )
        )
        seq += 1
    if node == "__interrupt__":
        rows.append(
            AgentTraceEvent(
                execution=execution,
                seq=seq,
                node="human_approval",
                event_type="interrupt",
                payload={"awaiting": "reviewer", "summary": "paused: awaiting reviewer approval"},
            )
        )
    AgentTraceEvent.objects.bulk_create(rows)
    execution.current_node = node if node != "__interrupt__" else "human_approval"
    execution.save(update_fields=["current_node", "updated_at"])


@transaction.atomic
def persist_evaluation(execution: AgentExecution, values: dict) -> None:
    run = execution.evaluation_run
    ev = values.get("evaluation")
    if not ev:
        return
    run.findings.all().delete()
    run.assessments.all().delete()
    run.alignments.all().delete()
    run.skill_gaps.all().delete()
    run.status = RunStatus.COMPLETED
    run.analyzer_version = ev["analyzer_version"]
    run.archive_sha256 = ev["archive_sha256"]
    run.report_digest = ev["report_digest"]
    run.taxonomy_version = values.get("taxonomy_version", "")
    run.dataset_version = values.get("dataset_version", "")
    run.metrics = ev["metrics"]
    run.test_summary = ev["tests"]
    run.report = {
        "frameworks": ev["frameworks"],
        "severity_counts": ev["severity_counts"],
        "derived_metrics": ev["derived_metrics"],
        "grpc_trace": ev["grpc_trace"],
        "learning_plan": values.get("learning_plan", []),
        "job_id": ev["job_id"],
    }
    run.anomaly = values.get("anomaly", {})
    run.finished_at = timezone.now()
    run.save()
    ArchitectureFinding.objects.bulk_create(
        ArchitectureFinding(evaluation_run=run, **f) for f in values.get("findings", [])
    )
    comps = {c.code: c for c in Competency.objects.all()}
    profiles = {p.code: p for p in JobMarketProfile.objects.all()}
    CompetencyAssessment.objects.bulk_create(
        CompetencyAssessment(
            evaluation_run=run,
            competency=comps[c["code"]],
            score=Decimal(str(c["score"])),
            level=c["level"],
            explanation=c["signals"],
        )
        for c in values.get("competency_scores", [])
    )
    JobAlignment.objects.bulk_create(
        JobAlignment(
            evaluation_run=run,
            job_profile=profiles[a["job_profile"]],
            alignment_score=Decimal(str(a["alignment_score"])),
            covered_requirements=a["covered_requirements"],
            total_requirements=a["total_requirements"],
        )
        for a in values.get("alignments", [])
    )
    SkillGap.objects.bulk_create(
        SkillGap(
            evaluation_run=run,
            job_profile=profiles[g["job_profile"]],
            competency=comps[g["competency"]],
            required_level=g["required_level"],
            demonstrated_level=g["demonstrated_level"],
            severity=g["severity"],
            priority=Decimal(str(g["priority"])),
            explanation=g["explanation"],
            recommendations=g["recommendations"],
        )
        for g in values.get("skill_gaps", [])
    )
    execution.defense_questions.all().delete()
    DefenseQuestion.objects.bulk_create(
        DefenseQuestion(
            execution=execution,
            order=i,
            competency=comps.get(q.get("competency") or ""),
            question=q["question"],
            rationale=q.get("rationale", ""),
            evidence_ref=q.get("evidence_ref", "")[:200],
            source=q["source"],
        )
        for i, q in enumerate(values.get("defense_questions", []), 1)
    )


@transaction.atomic
def persist_credential(execution: AgentExecution, values: dict) -> VerifiableCredential | None:
    issued = values.get("credential")
    if not issued or values.get("credential_status") != "ISSUED":
        return None
    doc = issued["credential"]
    run = execution.evaluation_run
    credential = VerifiableCredential.objects.create(
        credential_id=doc["id"],
        student=run.submission.student,
        evaluation_run=run,
        issuer_did=doc["issuer"]["id"],
        subject_did=doc["credentialSubject"]["id"],
        credential_type=doc["type"][-1],
        document=doc,
        commitment=issued["commitment"],
        salt=issued["salt"],
        issued_at=parse_datetime(doc["validFrom"]) or timezone.now(),
    )
    r = issued["receipt"]
    BlockchainReceipt.objects.create(
        credential=credential,
        tx_hash=r["tx_hash"],
        block_number=r["block_number"],
        chain_id=r["chain_id"],
        contract_address=r["contract_address"],
        gas_used=r["gas_used"],
        status=r["status"],
    )
    return credential


def finalize(execution: AgentExecution, result: dict) -> None:
    """Map the graph outcome to execution / run / submission statuses."""
    values = result["values"]
    run = execution.evaluation_run
    submission = execution.submission
    persist_evaluation(execution, values)
    if result["interrupts"]:
        execution.status = ExecutionStatus.AWAITING_APPROVAL
        execution.approval_status = ApprovalStatus.PENDING
        submission.status = SubmissionStatus.AWAITING_APPROVAL
    else:
        credential = persist_credential(execution, values)
        exec_status, sub_status = TERMINAL.get(values.get("status", "FAILED"), TERMINAL["FAILED"])
        execution.status, submission.status = exec_status, sub_status
        execution.final_report = values.get("final_report", {})
        execution.error = values.get("error", "")
        if values.get("approval_status") == "NOT_REQUIRED" or not values.get("eligibility"):
            execution.approval_status = ApprovalStatus.NOT_REQUIRED
        if not values.get("evaluation"):
            run.status = RunStatus.FAILED
            run.error = values.get("error", "")[:2000]
            run.finished_at = timezone.now()
            run.save(update_fields=["status", "error", "finished_at"])
        notify(
            "evaluation.completed",
            {
                "submission": str(submission.public_id),
                "run": run.id,
                "status": values.get("status"),
            },
        )
        if credential:
            notify("credential.issued", {"credential_id": credential.credential_id, "run": run.id})
    execution.save()
    submission.save(update_fields=["status", "updated_at"])
