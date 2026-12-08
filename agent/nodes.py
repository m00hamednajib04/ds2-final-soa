"""LangGraph nodes. Each node returns a partial state update plus a trace event."""

from __future__ import annotations

import base64
import time
from datetime import UTC, datetime

from langgraph.runtime import Runtime
from langgraph.types import interrupt

from agent.llm import FallbackQuestionGenerator, LLMError, evidence_context, review_questions
from agent.mcp_client import McpToolError
from agent.state import AgentContext, AgentState
from skills.anomaly import default_detector


def _event(node: str, summary: str, **data) -> dict:
    return {
        "node": node,
        "at": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "summary": summary,
        **data,
    }


def intake(state: AgentState) -> dict:
    missing = [k for k in ("submission_id", "student_did") if not state.get(k)]
    if missing:
        return {
            "status": "FAILED",
            "error": f"missing input: {', '.join(missing)}",
            "trace": [_event("intake", "invalid input", missing=missing)],
        }
    return {
        "status": "RUNNING",
        "evaluation_attempts": 0,
        "question_revisions": 0,
        "question_feedback": [],
        "approval_status": "NOT_REQUIRED",
        "credential_status": "NOT_ISSUED",
        "error": "",
        "trace": [_event("intake", f"submission {state['submission_id']} accepted")],
    }


def evaluate_repository(state: AgentState, runtime: Runtime[AgentContext]) -> dict:
    """Stages 2-3: repository evaluation + AST/security audit via MCP → gRPC evaluator."""
    ctx = runtime.context
    attempt = state.get("evaluation_attempts", 0) + 1
    start = time.monotonic()
    try:
        archive = ctx.archive_loader(state["submission_id"])
        audit, call = ctx.tools.call_tool(
            "audit_repository",
            {
                "submission_ref": state["submission_id"],
                "archive_b64": base64.b64encode(archive).decode(),
                "run_tests": ctx.run_tests,
            },
        )
    except (McpToolError, OSError, ValueError) as exc:
        return {
            "evaluation_attempts": attempt,
            "error": f"evaluation attempt {attempt} failed: {exc}"[:500],
            "mcp_calls": [{"name": "audit_repository", "ok": False, "attempt": attempt}],
            "trace": [
                _event("evaluate_repository", f"attempt {attempt} failed", error=str(exc)[:300])
            ],
        }
    findings = audit.pop("findings")
    return {
        "evaluation_attempts": attempt,
        "evaluation": audit,
        "findings": findings,
        "error": "",
        "mcp_calls": [{**call, "attempt": attempt}],
        "trace": [
            _event(
                "evaluate_repository",
                f"{len(findings)} findings, tests {audit['tests']['status']}",
                grpc=audit["grpc_trace"],
                severity_counts=audit["severity_counts"],
                report_digest=audit["report_digest"],
                seconds=round(time.monotonic() - start, 2),
            )
        ],
    }


def extract_competencies(state: AgentState, runtime: Runtime[AgentContext]) -> dict:
    """Stage 4: competency evidence (checked against the MCP taxonomy) + anomaly check."""
    taxonomy, call = runtime.context.tools.read_resource("skillgraph://competencies")
    known = {c["code"] for c in taxonomy["competencies"]}
    scores = state["evaluation"]["competencies"]
    unknown = [c["code"] for c in scores if c["code"] not in known]
    if unknown:
        return {"status": "FAILED", "error": f"unknown competencies {unknown}"}
    anomaly = default_detector().score_metrics(state["evaluation"]["derived_metrics"])
    top = sorted(scores, key=lambda c: -c["score"])[:3]
    return {
        "competency_scores": scores,
        "taxonomy_version": taxonomy["version"],
        "anomaly": anomaly,
        "mcp_calls": [call],
        "trace": [
            _event(
                "extract_competencies",
                "top: " + ", ".join(f"{c['code']}={c['score']:.0f}" for c in top),
                anomaly=anomaly["is_anomaly"],
            )
        ],
    }


def analyze_skill_gaps(state: AgentState, runtime: Runtime[AgentContext]) -> dict:
    """Stages 5-6: job-market alignment (resource) and skill-gap analysis (tool)."""
    tools = runtime.context.tools
    profiles, res_call = tools.read_resource("skillgraph://job-profiles")
    result, call = tools.call_tool(
        "analyze_skill_gaps", {"competencies": state["competency_scores"]}
    )
    best = result["alignments"][0]
    return {
        "dataset_version": profiles["version"],
        "alignments": result["alignments"],
        "skill_gaps": result["gaps"],
        "learning_plan": result["learning_plan"],
        "mcp_calls": [res_call, call],
        "trace": [
            _event(
                "analyze_skill_gaps",
                f"best match {best['job_profile']} {best['alignment_score']:.1f}%, "
                f"{len(result['gaps'])} gaps",
            )
        ],
    }


def generate_defense_questions(state: AgentState, runtime: Runtime[AgentContext]) -> dict:
    """Stage 7: Socratic oral-defense questions (LLM when configured, else fallback)."""
    generator = runtime.context.questions
    context = evidence_context(state)
    feedback = state.get("question_feedback", [])
    try:
        questions = generator.generate(context, feedback)
        source, note = questions[0]["source"] if questions else "LLM", ""
    except LLMError as exc:
        questions = FallbackQuestionGenerator().generate(context, [])
        source, note = "FALLBACK", str(exc)
    return {
        "defense_questions": questions,
        "question_source": source,
        "messages": [{"role": "generator", "provider": generator.provider, "source": source}],
        "trace": [
            _event(
                "generate_defense_questions",
                f"{len(questions)} questions from {source}"
                + (f" (revision {state.get('question_revisions', 0)})" if feedback else ""),
                fallback_reason=note,
            )
        ],
    }


def review_defense_questions(state: AgentState) -> dict:
    """Correction loop: deterministic review; failing sets feedback for regeneration."""
    issues = review_questions(state["defense_questions"], state)
    revisions = state.get("question_revisions", 0)
    if issues and revisions + 1 >= 3:
        # revisions exhausted: guaranteed-valid deterministic questions
        questions = FallbackQuestionGenerator().generate(evidence_context(state), [])
        return {
            "defense_questions": questions,
            "question_source": "FALLBACK",
            "question_feedback": [],
            "question_revisions": revisions + 1,
            "trace": [_event("review_defense_questions", "revisions exhausted, using fallback")],
        }
    return {
        "question_feedback": issues,
        "question_revisions": revisions + (1 if issues else 0),
        "messages": [{"role": "reviewer", "issues": issues}],
        "trace": [
            _event(
                "review_defense_questions",
                "approved" if not issues else f"{len(issues)} issue(s), requesting revision",
                issues=issues,
            )
        ],
    }


def _evidence(state: AgentState) -> dict:
    ev = state["evaluation"]
    return {
        "analyzer_version": ev["analyzer_version"],
        "taxonomy_version": state["taxonomy_version"],
        "dataset_version": state["dataset_version"],
        "report_digest": ev["report_digest"],
        "syntax_errors": int(ev["metrics"].get("syntax_errors", 0)),
        "high_security_findings": sum(
            f["severity"] == "HIGH" and f["category"] == "SECURITY" for f in state["findings"]
        ),
        "tests": ev["tests"],
    }


def _credential_args(state: AgentState) -> dict:
    return {
        "subject_did": state["student_did"],
        "competencies": state["competency_scores"],
        "alignments": state["alignments"],
        "evidence": _evidence(state),
    }


def check_eligibility(state: AgentState, runtime: Runtime[AgentContext]) -> dict:
    """Stage 8: eligibility via MCP prepare_verifiable_credential (no signature yet)."""
    result, call = runtime.context.tools.call_tool(
        "prepare_verifiable_credential", _credential_args(state)
    )
    failed = [c["rule"] for c in result["checks"] if not c["passed"]]
    return {
        "eligibility": {"eligible": result["eligible"], "checks": result["checks"]},
        "approval_status": "PENDING" if result["eligible"] else "NOT_REQUIRED",
        "mcp_calls": [call],
        "trace": [
            _event(
                "check_eligibility",
                "eligible" if result["eligible"] else f"not eligible: {', '.join(failed)}",
            )
        ],
    }


def human_approval(state: AgentState) -> dict:
    """Human-in-the-loop gate: pauses the persisted thread until a REVIEWER decides."""
    decision = interrupt(
        {
            "type": "credential_approval",
            "submission_id": state["submission_id"],
            "eligibility": state["eligibility"],
            "anomaly": state.get("anomaly", {}),
            "questions": len(state.get("defense_questions", [])),
        }
    )
    approved = decision.get("decision") == "APPROVE"
    return {
        "approval": decision,
        "approval_status": "APPROVED" if approved else "REJECTED",
        "status": "RUNNING",
        "trace": [
            _event(
                "human_approval",
                f"reviewer decision {decision.get('decision')}",
                reviewer_ref=decision.get("reviewer_ref"),
            )
        ],
    }


def issue_credential(state: AgentState, runtime: Runtime[AgentContext]) -> dict:
    """Stage 9: sign + anchor via MCP issue_verifiable_credential."""
    args = {
        **_credential_args(state),
        "approval": {
            "decision": state["approval"]["decision"],
            "reviewer_ref": state["approval"]["reviewer_ref"],
        },
    }
    try:
        result, call = runtime.context.tools.call_tool("issue_verifiable_credential", args)
    except McpToolError as exc:
        return {
            "credential_status": "FAILED",
            "error": f"issuance failed: {exc}"[:500],
            "mcp_calls": [{"name": "issue_verifiable_credential", "ok": False}],
            "trace": [_event("issue_credential", "issuance failed", error=str(exc)[:300])],
        }
    return {
        "credential": result,
        "credential_status": "ISSUED",
        "mcp_calls": [call],
        "trace": [
            _event(
                "issue_credential",
                f"anchored in block {result['receipt']['block_number']}",
                tx_hash=result["receipt"]["tx_hash"],
                commitment=result["commitment"],
            )
        ],
    }


def final_report(state: AgentState) -> dict:
    """Stage 10: summary; measured evidence and generated content are kept separate."""
    if state.get("error") and not state.get("evaluation"):
        status = "FAILED"
    elif state.get("credential_status") == "ISSUED":
        status = "COMPLETED"
    elif state.get("approval_status") == "REJECTED":
        status = "REJECTED"
    elif state.get("credential_status") == "FAILED":
        status = "FAILED"
    elif state.get("eligibility") and not state["eligibility"]["eligible"]:
        status = "NOT_ELIGIBLE"
    else:
        status = "COMPLETED"
    ev = state.get("evaluation", {})
    report = {
        "status": status,
        "measured": {
            "report_digest": ev.get("report_digest"),
            "severity_counts": ev.get("severity_counts"),
            "tests": ev.get("tests", {}).get("status"),
            "competencies": {c["code"]: c["level"] for c in state.get("competency_scores", [])},
            "best_alignment": (state.get("alignments") or [None])[0],
            "gap_count": len(state.get("skill_gaps", [])),
            "anomaly": state.get("anomaly", {}).get("is_anomaly"),
        },
        "generated": {
            "defense_questions": len(state.get("defense_questions", [])),
            "question_source": state.get("question_source"),
            "question_revisions": state.get("question_revisions", 0),
        },
        "credential": {
            "status": state.get("credential_status"),
            "commitment": state.get("credential", {}).get("commitment"),
            "tx_hash": state.get("credential", {}).get("receipt", {}).get("tx_hash"),
        },
        "mcp_calls": len(state.get("mcp_calls", [])),
        "error": state.get("error", ""),
    }
    return {
        "status": status,
        "final_report": report,
        "trace": [_event("final_report", f"workflow finished: {status}")],
    }
