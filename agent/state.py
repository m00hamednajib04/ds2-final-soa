"""Typed LangGraph state and runtime context for the evaluation workflow."""

from __future__ import annotations

import operator
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

MAX_EVALUATION_ATTEMPTS = 2
MAX_QUESTION_REVISIONS = 2

Status = Literal["RUNNING", "AWAITING_APPROVAL", "COMPLETED", "FAILED", "NOT_ELIGIBLE", "REJECTED"]


class AgentState(TypedDict, total=False):
    # identity (no PII: pseudonymous DID and opaque submission reference)
    submission_id: str
    student_did: str
    # evaluation evidence (measured)
    evaluation_attempts: int
    evaluation: dict[str, Any]
    findings: list[dict]
    competency_scores: list[dict]
    anomaly: dict[str, Any]
    taxonomy_version: str
    # job-market alignment (measured)
    dataset_version: str
    alignments: list[dict]
    skill_gaps: list[dict]
    learning_plan: list[dict]
    # oral defense (generated; tagged LLM or FALLBACK)
    defense_questions: list[dict]
    question_feedback: list[str]
    question_revisions: int
    question_source: str
    # credential
    eligibility: dict[str, Any]
    approval: dict[str, Any]
    approval_status: Literal["NOT_REQUIRED", "PENDING", "APPROVED", "REJECTED"]
    credential: dict[str, Any]
    credential_status: Literal["NOT_ISSUED", "ISSUED", "FAILED"]
    # bookkeeping (append-only reducers)
    messages: Annotated[list[dict], operator.add]
    mcp_calls: Annotated[list[dict], operator.add]
    trace: Annotated[list[dict], operator.add]
    status: Status
    error: str
    final_report: dict[str, Any]


@dataclass
class AgentContext:
    """Runtime dependencies (never checkpointed)."""

    tools: Any  # agent.mcp_client.McpToolClient
    questions: Any  # agent.llm.QuestionGenerator
    archive_loader: Callable[[str], bytes]
    run_tests: bool = True
