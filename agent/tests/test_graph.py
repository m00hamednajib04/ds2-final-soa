"""Full LangGraph runs: real MCP protocol, real skills, real gRPC evaluator, real Anvil,
PostgreSQL checkpointer."""

import os
import uuid

import psycopg
import pytest

from agent.graph import build_graph
from agent.llm import FallbackQuestionGenerator
from agent.mcp_client import McpToolClient, memory_session_factory
from agent.runner import resume_thread, start_thread
from agent.state import AgentContext
from evaluator.client import EvaluatorClient
from mcp_server.server import create_server
from mcp_server.skillset import SkillSet
from skills.ast_architecture_auditor import PythonASTArchitectureAuditorSkill
from skills.credential_minter import W3CVerifiableCredentialMinterSkill
from skills.job_market_analyzer import JobMarketSkillGapAnalyzerSkill
from tests.fixtures import zip_repository

pytestmark = pytest.mark.integration
DB = os.environ["DATABASE_URL"]
DID = "did:tuniskill:" + "d" * 32


@pytest.fixture
def tools(sandbox_evaluator_target, registry_factory):
    skills = SkillSet(
        auditor=PythonASTArchitectureAuditorSkill(EvaluatorClient(sandbox_evaluator_target)),
        analyzer=JobMarketSkillGapAnalyzerSkill(),
        minter=W3CVerifiableCredentialMinterSkill(
            registry_factory, os.environ["ISSUER_PRIVATE_KEY"]
        ),
    )
    return McpToolClient(memory_session_factory(create_server(skills)), "memory")


def _context(tools, repo="good_library", questions=None, loader=None):
    return AgentContext(
        tools=tools,
        questions=questions or FallbackQuestionGenerator(),
        archive_loader=loader or (lambda ref: zip_repository(repo)),
    )


def _checkpoint_rows(thread_id: str) -> int:
    with psycopg.connect(DB) as conn:
        return conn.execute(
            "SELECT count(*) FROM checkpoints WHERE thread_id = %s", (thread_id,)
        ).fetchone()[0]


def test_graph_structure_has_cycles_and_branches():
    graph = build_graph().get_graph()
    edges = {(e.source, e.target) for e in graph.edges}
    assert ("evaluate_repository", "evaluate_repository") in edges  # retry cycle
    assert ("review_defense_questions", "generate_defense_questions") in edges  # correction loop
    assert ("check_eligibility", "final_report") in edges
    assert ("human_approval", "issue_credential") in edges


def test_happy_path_interrupt_persist_resume_issue(tools):
    thread = str(uuid.uuid4())
    updates = []
    first = start_thread(
        DB,
        thread,
        {"submission_id": "sub-good", "student_did": DID},
        _context(tools),
        on_update=lambda node, upd: updates.append(node),
    )
    assert first["next"] == ["human_approval"]
    assert first["interrupts"][0]["type"] == "credential_approval"
    assert first["values"]["eligibility"]["eligible"] is True
    assert updates[:5] == [
        "intake",
        "evaluate_repository",
        "extract_competencies",
        "analyze_skill_gaps",
        "generate_defense_questions",
    ]
    assert _checkpoint_rows(thread) >= 8  # state persisted in PostgreSQL

    # Resume from a fresh connection/graph: proves the paused state lives in PostgreSQL.
    done = resume_thread(
        DB,
        thread,
        {"decision": "APPROVE", "reviewer_ref": "rev-1", "comment": "ok"},
        _context(tools),
    )
    values = done["values"]
    assert done["next"] == []
    assert values["status"] == "COMPLETED" and values["credential_status"] == "ISSUED"
    assert values["credential"]["receipt"]["status"] == 1
    names = [c["name"] for c in values["mcp_calls"]]
    assert names == [
        "audit_repository",
        "skillgraph://competencies",
        "skillgraph://job-profiles",
        "analyze_skill_gaps",
        "prepare_verifiable_credential",
        "issue_verifiable_credential",
    ]
    assert values["final_report"]["measured"]["tests"] == "PASSED"
    assert values["final_report"]["generated"]["question_source"] == "FALLBACK"
    verified, _ = tools.call_tool(
        "verify_credential",
        {"credential": values["credential"]["credential"], "salt": values["credential"]["salt"]},
    )
    assert verified["valid"] is True


def test_rejection_path(tools):
    thread = str(uuid.uuid4())
    start_thread(DB, thread, {"submission_id": "s", "student_did": DID}, _context(tools))
    done = resume_thread(
        DB, thread, {"decision": "REJECT", "reviewer_ref": "rev-1"}, _context(tools)
    )
    assert done["values"]["status"] == "REJECTED"
    assert done["values"]["credential_status"] == "NOT_ISSUED"


def test_vulnerable_repo_is_not_eligible_and_never_interrupts(tools):
    thread = str(uuid.uuid4())
    out = start_thread(
        DB, thread, {"submission_id": "s", "student_did": DID}, _context(tools, "vulnerable_app")
    )
    assert out["next"] == [] and out["interrupts"] == []
    assert out["values"]["status"] == "NOT_ELIGIBLE"
    assert out["values"]["anomaly"]["is_anomaly"] is True


def test_evaluation_retry_cycle(tools):
    calls = {"n": 0}

    def flaky_loader(ref):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("transient storage error")
        return zip_repository("good_library")

    thread = str(uuid.uuid4())
    out = start_thread(
        DB, thread, {"submission_id": "s", "student_did": DID}, _context(tools, loader=flaky_loader)
    )
    assert out["values"]["evaluation_attempts"] == 2
    nodes = [e["node"] for e in out["values"]["trace"]]
    assert nodes[:3] == ["intake", "evaluate_repository", "evaluate_repository"]


def test_permanent_evaluation_failure_ends_in_failed_report(tools):
    def broken(ref):
        raise OSError("archive missing")

    out = start_thread(
        DB,
        str(uuid.uuid4()),
        {"submission_id": "s", "student_did": DID},
        _context(tools, loader=broken),
    )
    assert out["values"]["status"] == "FAILED"
    assert out["values"]["evaluation_attempts"] == 2


class FlakyGenerator:
    """Returns an invalid set first (no evidence refs), then valid questions."""

    provider = "test-double"

    def __init__(self):
        self.calls = []

    def generate(self, context, feedback):
        self.calls.append(list(feedback))
        if len(self.calls) == 1:
            return [{"question": "Tell me about it", "evidence_ref": "?", "source": "LLM"}]
        return [{**q, "source": "LLM"} for q in FallbackQuestionGenerator().generate(context, [])]


def test_question_correction_loop(tools):
    gen = FlakyGenerator()
    out = start_thread(
        DB,
        str(uuid.uuid4()),
        {"submission_id": "s", "student_did": DID},
        _context(tools, questions=gen),
    )
    values = out["values"]
    assert len(gen.calls) == 2 and gen.calls[1], "second call receives reviewer feedback"
    assert values["question_revisions"] == 1
    nodes = [e["node"] for e in values["trace"]]
    assert nodes.count("generate_defense_questions") == 2
    assert nodes.count("review_defense_questions") == 2
    assert values["question_source"] == "LLM"
