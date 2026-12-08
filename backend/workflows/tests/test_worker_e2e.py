"""End-to-end: REST submission → DB worker → LangGraph (Postgres checkpoints) → real MCP
protocol → real gRPC sandboxed evaluator → reviewer approval over REST → on-chain anchoring
on live Anvil → public verification endpoint → SSE trace stream."""

import json
import os

import pytest
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from agent.llm import FallbackQuestionGenerator
from agent.mcp_client import McpToolClient, memory_session_factory
from agent.state import AgentContext
from evaluator.client import EvaluatorClient
from mcp_server.server import create_server
from mcp_server.skillset import SkillSet
from skills.ast_architecture_auditor import PythonASTArchitectureAuditorSkill
from skills.credential_minter import W3CVerifiableCredentialMinterSkill
from skills.job_market_analyzer import JobMarketSkillGapAnalyzerSkill
from submissions.repository_fetcher import load_submission_archive
from tests.fixtures import zip_repository
from workflows import worker
from workflows.models import AgentExecution, ExecutionStatus


async def _collect(resp) -> bytes:
    return b"".join([chunk async for chunk in resp.streaming_content])


def read_stream(resp) -> str:
    from asgiref.sync import async_to_sync

    return async_to_sync(_collect)(resp).decode()


pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


def _context(evaluator_target, registry_factory, loader=load_submission_archive):
    skills = SkillSet(
        auditor=PythonASTArchitectureAuditorSkill(EvaluatorClient(evaluator_target)),
        analyzer=JobMarketSkillGapAnalyzerSkill(),
        minter=W3CVerifiableCredentialMinterSkill(
            registry_factory, os.environ["ISSUER_PRIVATE_KEY"]
        ),
    )
    return AgentContext(
        tools=McpToolClient(memory_session_factory(create_server(skills)), "memory"),
        questions=FallbackQuestionGenerator(),
        archive_loader=loader,
    )


def _submit(client, repo="good_library"):
    resp = client.post(
        "/api/v1/submissions/",
        {"title": repo, "archive": _upload(repo)},
        format="multipart",
    )
    assert resp.status_code == 201, resp.content
    return resp.json()


def _upload(repo):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(f"{repo}.zip", zip_repository(repo), "application/zip")


def _sse(execution_id, token):
    resp = Client().get(f"/api/v1/executions/{execution_id}/events/?token={token}")
    assert resp.status_code == 200
    assert resp["Content-Type"] == "text/event-stream"
    body = read_stream(resp)
    frames = [f for f in body.split("\n\n") if f.strip()]
    return [
        (
            next(line[7:] for line in f.splitlines() if line.startswith("event: ")),
            json.loads(next(line[6:] for line in f.splitlines() if line.startswith("data: "))),
        )
        for f in frames
    ]


def test_full_workflow_through_django(
    client_for, seeded_taxonomy, sandbox_evaluator_target, registry_factory, monkeypatch
):
    student = client_for("STUDENT")
    reviewer = client_for("REVIEWER")
    created = _submit(student)
    ctx = _context(sandbox_evaluator_target, registry_factory)

    # 1st pass: runs until the human approval interrupt
    execution = worker.claim_next()
    assert execution is not None and execution.locked_by == worker.WORKER_ID
    execution = worker.process(execution, ctx)
    assert execution.status == ExecutionStatus.AWAITING_APPROVAL, execution.error
    assert worker.claim_next() is None  # nothing else queued

    run = execution.evaluation_run
    assert run.status == "COMPLETED" and len(run.report_digest) == 64
    assert run.assessments.count() == 9
    assert run.alignments.count() == 8
    assert run.test_summary["status"] == "PASSED"
    assert execution.defense_questions.count() >= 3
    events = list(execution.events.order_by("seq").values_list("event_type", "node"))
    assert ("node", "evaluate_repository") in events
    assert ("mcp_call", "evaluate_repository") in events
    assert events[-1] == ("interrupt", "human_approval")

    status = student.get(f"/api/v1/submissions/{created['public_id']}/status/").json()
    assert status["status"] == "AWAITING_APPROVAL"

    # SSE replays the trace and stops at the approval pause
    token = str(RefreshToken.for_user(student.user).access_token)
    frames = _sse(execution.pk, token)
    kinds = [k for k, _ in frames]
    assert kinds.count("trace") == len(events) and kinds[-1] == "end"
    assert frames[-1][1]["status"] == "AWAITING_APPROVAL"
    assert Client().get(f"/api/v1/executions/{execution.pk}/events/").status_code == 401
    outsider = str(RefreshToken.for_user(client_for("STUDENT").user).access_token)
    assert (
        Client().get(f"/api/v1/executions/{execution.pk}/events/?token={outsider}").status_code
        == 404
    )

    # reviewer approves over REST → worker resumes the checkpointed thread
    resp = reviewer.post(
        f"/api/v1/executions/{execution.pk}/approval/",
        {"decision": "APPROVE", "comment": "defense passed"},
        format="json",
    )
    assert resp.status_code == 200, resp.content
    execution = worker.process(worker.claim_next(), ctx)
    assert execution.status == ExecutionStatus.COMPLETED, execution.error
    assert execution.final_report["status"] == "COMPLETED"
    credential = run.__class__.objects.get(pk=run.pk).credential
    assert credential.receipt.status == 1
    assert credential.student.user_id == student.user.id
    assert credential.subject_did == student.user.student_profile.did

    # holder fetches the credential (with private salt) and an employer verifies it publicly
    held = student.get("/api/v1/credentials/").json()["results"][0]
    assert held["salt"].startswith("0x")
    monkeypatch.setattr("credentials.views.registry_factory", registry_factory)
    anon = Client()
    ok = anon.post(
        "/api/v1/credentials/verify/",
        {"credential": held["document"], "salt": held["salt"]},
        content_type="application/json",
    ).json()
    assert ok["valid"] is True and ok["onchain"]["exists"] is True
    tampered = json.loads(json.dumps(held["document"]))
    tampered["credentialSubject"]["competencies"][0]["level"] = 5
    bad = anon.post(
        "/api/v1/credentials/verify/",
        {"credential": tampered, "salt": held["salt"]},
        content_type="application/json",
    ).json()
    assert bad["valid"] is False and bad["errors"]

    # report exposes the gRPC exchange and learning plan; reviewer adds mentor feedback
    report = student.get(f"/api/v1/evaluations/{run.pk}/report/").json()
    assert [t["rpc"] for t in report["grpc_trace"]] == [
        "SubmitEvaluation",
        "GetEvaluationStatus",
        "GetEvaluationResult",
    ]
    assert report["learning_plan"] and report["defense_questions"]
    fb = reviewer.post(
        f"/api/v1/evaluations/{run.pk}/feedback/",
        {"rating": 4, "comment": "clear layering, add API docs"},
        format="json",
    )
    assert fb.status_code == 201
    employer = client_for("EMPLOYER")
    talent = employer.get("/api/v1/talent/").json()["results"][0]
    assert talent["subject_did"] == credential.subject_did
    assert talent["mentor_feedback"] == [{"rating": 4, "comment": "clear layering, add API docs"}]

    # GraphQL credential verification re-checks signature and the on-chain anchor
    monkeypatch.setattr("api.graphql_schema._registry_factory", registry_factory)
    gql = employer.post(
        "/graphql/",
        {
            "query": "query($id: String!) { credentialVerification(credentialId: $id) "
            "{ valid signatureValid anchored revoked errors } }",
            "variables": {"id": credential.credential_id},
        },
        format="json",
    ).json()
    assert gql["data"]["credentialVerification"] == {
        "valid": True,
        "signatureValid": True,
        "anchored": True,
        "revoked": False,
        "errors": [],
    }

    # DID resolution: issuer did:pkh document, pseudonymous subject
    issuer = anon.get(f"/api/v1/did/{credential.issuer_did}/").json()
    assert issuer["verificationMethod"][0]["type"] == "EcdsaSecp256k1RecoveryMethod2020"
    subject = anon.get(f"/api/v1/did/{credential.subject_did}/").json()
    assert subject["issued_credentials"] == 1 and "email" not in json.dumps(subject)


def test_worker_marks_unreadable_submission_failed(
    client_for, seeded_taxonomy, evaluator_target, registry_factory
):
    student = client_for("STUDENT")
    _submit(student)

    def broken_loader(ref):
        raise OSError("storage unavailable")

    execution = worker.process(
        worker.claim_next(), _context(evaluator_target, registry_factory, broken_loader)
    )
    assert execution.status == ExecutionStatus.FAILED
    assert "storage unavailable" in execution.error
    assert execution.evaluation_run.status == "FAILED"
    assert execution.submission.status == "FAILED"
    attempts = execution.events.filter(node="evaluate_repository", event_type="node").count()
    assert attempts == 2  # bounded retry loop (MAX_EVALUATION_ATTEMPTS)
    assert AgentExecution.objects.filter(status=ExecutionStatus.QUEUED).count() == 0
