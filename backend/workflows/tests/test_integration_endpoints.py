import json

import httpx
import pytest
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from workflows import webhooks
from workflows.models import AgentTraceEvent, ExecutionStatus


async def _collect(resp) -> bytes:
    return b"".join([chunk async for chunk in resp.streaming_content])


def read_stream(resp) -> str:
    from asgiref.sync import async_to_sync

    return async_to_sync(_collect)(resp).decode()


pytestmark = pytest.mark.django_db


def _frames(resp):
    body = read_stream(resp)
    return [f for f in body.split("\n\n") if f.strip()]


def test_sse_resumes_after_last_event_id(completed_run, client_for):
    execution = completed_run().execution
    for seq in (1, 2, 3):
        AgentTraceEvent.objects.create(
            execution=execution, seq=seq, node="n", event_type="node", payload={"i": seq}
        )
    execution.status = ExecutionStatus.COMPLETED
    execution.save()
    reviewer = client_for("REVIEWER").user
    token = str(RefreshToken.for_user(reviewer).access_token)
    resp = Client().get(
        f"/api/v1/executions/{execution.pk}/events/",
        headers={"Authorization": f"Bearer {token}", "Last-Event-ID": "2"},
    )
    frames = _frames(resp)
    assert frames[0].startswith("id: 3\nevent: trace")
    assert frames[-1].startswith("event: end")
    assert (
        Client().get(f"/api/v1/executions/{execution.pk}/events/?token=garbage").status_code == 401
    )


def test_employer_cannot_stream_executions(completed_run, client_for):
    token = str(RefreshToken.for_user(client_for("EMPLOYER").user).access_token)
    url = f"/api/v1/executions/{completed_run().execution.pk}/events/?token={token}"
    assert Client().get(url).status_code == 404


def test_system_status_reports_services(client_for):
    resp = client_for("REVIEWER").get("/api/v1/system/status/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["services"]["database"]["ok"] is True
    assert set(body["services"]) == {"database", "blockchain", "mcp"}
    assert "submissions" in body["counts"]
    assert client_for("STUDENT").get("/api/v1/system/status/").status_code == 403


def test_verify_rejects_malformed_salt():
    resp = Client().post(
        "/api/v1/credentials/verify/",
        {"credential": {}, "salt": "nope"},
        content_type="application/json",
    )
    assert resp.status_code == 400


def test_verify_reports_structure_errors_without_chain(monkeypatch):
    def no_chain(_):
        raise AssertionError("chain must not be queried for structurally invalid input")

    monkeypatch.setattr("credentials.views.registry_factory", no_chain)
    resp = Client().post(
        "/api/v1/credentials/verify/",
        {"credential": {"type": ["VerifiableCredential"]}, "salt": "0x" + "1" * 64},
        content_type="application/json",
    )
    assert resp.status_code == 200
    assert resp.json()["valid"] is False


def test_did_resolution_rejects_unknown_method():
    assert Client().get("/api/v1/did/did:web:example.com/").status_code == 404


def test_webhook_sends_ids_only(settings, monkeypatch):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200)

    settings.N8N_WEBHOOK_URL = "http://n8n.test/webhook/tuniskill"
    transport = httpx.MockTransport(handler)

    def post(url, **kw):
        with httpx.Client(transport=transport) as c:
            return c.post(url, **kw)

    monkeypatch.setattr(webhooks.httpx, "post", post)
    assert webhooks.notify("credential.issued", {"credential_id": "urn:uuid:1", "run": 4})
    assert seen == [{"event": "credential.issued", "credential_id": "urn:uuid:1", "run": 4}]


def test_webhook_disabled_and_failure_tolerant(settings):
    settings.N8N_WEBHOOK_URL = ""
    assert webhooks.notify("x", {}) is False
    settings.N8N_WEBHOOK_URL = "http://127.0.0.1:9/unreachable"
    assert webhooks.notify("x", {}) is False


def test_reviewer_can_revoke_credential_and_student_cannot(
    completed_run, issue_fake_credential, client_for, monkeypatch
):
    cred = issue_fake_credential(completed_run())
    url = f"/api/v1/credentials/{cred.credential_id}/revoke/"
    assert client_for("STUDENT").post(url).status_code == 403
    assert client_for("EMPLOYER").post(url).status_code == 403

    def fake_call_tool(self, name, arguments):
        assert name == "revoke_verifiable_credential"
        return {"receipt": {"tx_hash": "0x" + "a" * 64, "status": 1}}, {"ok": True}

    monkeypatch.setattr("agent.mcp_client.McpToolClient.call_tool", fake_call_tool)
    resp = client_for("REVIEWER").post(url)
    assert resp.status_code == 200, resp.content
    assert resp.json()["status"] == "REVOKED"
    cred.refresh_from_db()
    assert cred.status == "REVOKED"
