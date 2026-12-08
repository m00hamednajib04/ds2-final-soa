"""Conditional edges of the evaluation graph."""

from __future__ import annotations

from agent.state import MAX_EVALUATION_ATTEMPTS, AgentState


def after_intake(state: AgentState) -> str:
    return "final_report" if state.get("status") == "FAILED" else "evaluate_repository"


def after_evaluation(state: AgentState) -> str:
    if not state.get("error"):
        return "extract_competencies"
    if state.get("evaluation_attempts", 0) < MAX_EVALUATION_ATTEMPTS:
        return "evaluate_repository"  # retry cycle
    return "final_report"


def after_extraction(state: AgentState) -> str:
    return "final_report" if state.get("status") == "FAILED" else "analyze_skill_gaps"


def after_review(state: AgentState) -> str:
    return "generate_defense_questions" if state.get("question_feedback") else "check_eligibility"


def after_eligibility(state: AgentState) -> str:
    return "human_approval" if state["eligibility"]["eligible"] else "final_report"


def after_approval(state: AgentState) -> str:
    return "issue_credential" if state.get("approval_status") == "APPROVED" else "final_report"
