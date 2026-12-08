"""StateGraph definition of the TuniSkill evaluation workflow.

intake → evaluate_repository ⟲(retry) → extract_competencies → analyze_skill_gaps →
generate_defense_questions ⇄ review_defense_questions (correction loop) → check_eligibility →
[eligible] human_approval (interrupt) → [approved] issue_credential → final_report
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from agent import nodes, routing
from agent.state import AgentContext, AgentState


def build_graph(checkpointer=None):
    g = StateGraph(AgentState, context_schema=AgentContext)
    g.add_node("intake", nodes.intake)
    g.add_node("evaluate_repository", nodes.evaluate_repository)
    g.add_node("extract_competencies", nodes.extract_competencies)
    g.add_node("analyze_skill_gaps", nodes.analyze_skill_gaps)
    g.add_node("generate_defense_questions", nodes.generate_defense_questions)
    g.add_node("review_defense_questions", nodes.review_defense_questions)
    g.add_node("check_eligibility", nodes.check_eligibility)
    g.add_node("human_approval", nodes.human_approval)
    g.add_node("issue_credential", nodes.issue_credential)
    g.add_node("final_report", nodes.final_report)

    g.add_edge(START, "intake")
    g.add_conditional_edges("intake", routing.after_intake, ["evaluate_repository", "final_report"])
    g.add_conditional_edges(
        "evaluate_repository",
        routing.after_evaluation,
        ["evaluate_repository", "extract_competencies", "final_report"],
    )
    g.add_conditional_edges(
        "extract_competencies", routing.after_extraction, ["analyze_skill_gaps", "final_report"]
    )
    g.add_edge("analyze_skill_gaps", "generate_defense_questions")
    g.add_edge("generate_defense_questions", "review_defense_questions")
    g.add_conditional_edges(
        "review_defense_questions",
        routing.after_review,
        ["generate_defense_questions", "check_eligibility"],
    )
    g.add_conditional_edges(
        "check_eligibility", routing.after_eligibility, ["human_approval", "final_report"]
    )
    g.add_conditional_edges(
        "human_approval", routing.after_approval, ["issue_credential", "final_report"]
    )
    g.add_edge("issue_credential", "final_report")
    g.add_edge("final_report", END)
    return g.compile(checkpointer=checkpointer)
