"""Real MCP protocol tests (in-memory transport) against SkillGraphMCP with real skills."""

import base64
import os

import pytest

from agent.mcp_client import McpToolClient, McpToolError, memory_session_factory
from evaluator.client import EvaluatorClient
from mcp_server.server import create_server
from mcp_server.skillset import SkillSet
from skills.ast_architecture_auditor import PythonASTArchitectureAuditorSkill
from skills.credential_minter import W3CVerifiableCredentialMinterSkill
from skills.job_market_analyzer import JobMarketSkillGapAnalyzerSkill
from tests.fixtures import zip_repository


@pytest.fixture
def client(evaluator_target, request):
    factory = None
    if "registry_factory" in request.fixturenames:
        factory = request.getfixturevalue("registry_factory")
    skills = SkillSet(
        auditor=PythonASTArchitectureAuditorSkill(EvaluatorClient(evaluator_target)),
        analyzer=JobMarketSkillGapAnalyzerSkill(),
        minter=W3CVerifiableCredentialMinterSkill(factory, os.environ["ISSUER_PRIVATE_KEY"]),
    )
    return McpToolClient(memory_session_factory(create_server(skills)), "memory")


def test_capabilities_listed(client):
    caps = client.list_capabilities()
    assert caps["tools"] == [
        "analyze_skill_gaps",
        "audit_repository",
        "issue_verifiable_credential",
        "prepare_verifiable_credential",
        "revoke_verifiable_credential",
        "verify_credential",
    ]
    assert {"skillgraph://competencies", "skillgraph://job-profiles"} <= set(caps["resources"])
    assert "skillgraph://job-profiles/{code}" in caps["resource_templates"]


def test_resources_readable(client):
    taxonomy, record = client.read_resource("skillgraph://competencies")
    assert taxonomy["version"] == "1.0.0" and len(taxonomy["competencies"]) == 9
    assert record["kind"] == "resource" and record["ok"]
    profiles, _ = client.read_resource("skillgraph://job-profiles")
    assert len(profiles["profiles"]) == 8
    one, _ = client.read_resource("skillgraph://job-profiles/TN-DJANGO-DEV")
    assert one["market"] == "TN"
    did_doc, _ = client.read_resource("skillgraph://issuer/did-document")
    assert did_doc["id"].startswith("did:pkh:eip155:31337:")


def test_audit_then_gap_tools(client):
    archive = base64.b64encode(zip_repository("good_library")).decode()
    audit, record = client.call_tool(
        "audit_repository", {"submission_ref": "mcp-1", "archive_b64": archive, "run_tests": False}
    )
    assert record == {**record, "kind": "tool", "name": "audit_repository", "ok": True}
    assert audit["metrics"]["classes"] == 7
    gaps, _ = client.call_tool(
        "analyze_skill_gaps", {"competencies": audit["competencies"], "markets": ["EU"]}
    )
    assert gaps["alignments"] and all(a["market"] == "EU" for a in gaps["alignments"])
    assert gaps["learning_plan"]


def test_tool_errors_are_reported(client):
    with pytest.raises(McpToolError, match="invalid archive"):
        client.call_tool(
            "audit_repository",
            {"submission_ref": "x", "archive_b64": base64.b64encode(b"PKzz").decode()},
        )
    with pytest.raises(McpToolError, match="unknown job profiles"):
        client.call_tool(
            "analyze_skill_gaps",
            {
                "competencies": [{"code": "PY_CORE", "name": "x", "score": 1, "level": 0}],
                "profile_codes": ["NOPE"],
            },
        )
    with pytest.raises(McpToolError):
        client.call_tool("analyze_skill_gaps", {"competencies": [{"bogus": 1}]})


@pytest.mark.integration
def test_credential_tools_end_to_end(client, registry_factory, good_report):
    from skills.competency_engine import score_competencies
    from skills.job_market import align_profiles

    comps = score_competencies(good_report)["competencies"]
    args = {
        "subject_did": "did:tuniskill:" + "c" * 32,
        "competencies": comps,
        "alignments": align_profiles(comps)["alignments"],
        "evidence": {
            "analyzer_version": "1.0.0",
            "taxonomy_version": "1.0.0",
            "dataset_version": "1.0.0",
            "report_digest": good_report["report_digest"],
            "syntax_errors": 0,
            "high_security_findings": 0,
            "tests": good_report["tests"],
        },
    }
    prepared, _ = client.call_tool("prepare_verifiable_credential", args)
    assert prepared["eligible"] is True
    issued, _ = client.call_tool(
        "issue_verifiable_credential",
        {**args, "approval": {"decision": "APPROVE", "reviewer_ref": "reviewer-1"}},
    )
    assert issued["receipt"]["status"] == 1
    verified, _ = client.call_tool(
        "verify_credential", {"credential": issued["credential"], "salt": issued["salt"]}
    )
    assert verified["valid"] is True


def test_bearer_auth_middleware_blocks_unauthenticated_requests():
    import asyncio
    from mcp_server.server import _BearerAuthMiddleware

    async def ok_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    mw = _BearerAuthMiddleware(ok_app, "secret-token")

    async def call(headers):
        sent = []

        async def send(msg):
            sent.append(msg)

        async def receive():
            return {"type": "http.request", "body": b""}

        await mw({"type": "http", "headers": headers}, receive, send)
        return sent[0]["status"]

    assert asyncio.run(call([])) == 401
    assert asyncio.run(call([(b"authorization", b"Bearer wrong")])) == 401
    assert asyncio.run(call([(b"authorization", b"Bearer secret-token")])) == 200
