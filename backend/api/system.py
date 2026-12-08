"""Operational status for reviewers / the agent service (admin dashboard)."""

from __future__ import annotations

import json
import os

import httpx
from django.conf import settings
from django.db import connection
from django.db.models import Count
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsReviewerOrAgent
from credentials.models import VerifiableCredential
from submissions.models import ProjectSubmission
from workflows.models import AgentExecution


def _check_db() -> dict:
    with connection.cursor() as cur:
        cur.execute("select 1")
    return {"ok": True, "vendor": connection.vendor}


def _check_chain() -> dict:
    from blockchain.client import RegistryClient

    registry = RegistryClient.from_env()
    return {
        "ok": True,
        "chain_id": registry.chain_id,
        "block": registry.w3.eth.block_number,
        "registry": registry.address,
    }


def _check_mcp() -> dict:
    headers = {"Accept": "application/json, text/event-stream"}
    token = os.environ.get("MCP_AUTH_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = httpx.post(
        settings.MCP_SERVER_URL,
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        headers=headers,
        timeout=3,
    )
    return {"ok": resp.status_code < 400, "http_status": resp.status_code}


def _probe(fn) -> dict:
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - status page reports, never raises
        return {"ok": False, "error": type(exc).__name__}


def _counts(model, field="status") -> dict:
    return {r[field]: r["n"] for r in model.objects.values(field).annotate(n=Count("id"))}


class SystemStatusView(APIView):
    permission_classes = [IsReviewerOrAgent]

    @extend_schema(responses={200: OpenApiResponse()})
    def get(self, request):
        metrics_path = settings.REPO_ROOT / "reports" / "ml_metrics.json"
        ml = json.loads(metrics_path.read_text()) if metrics_path.exists() else None
        return Response(
            {
                "services": {
                    "database": _probe(_check_db),
                    "blockchain": _probe(_check_chain),
                    "mcp": _probe(_check_mcp),
                },
                "counts": {
                    "submissions": _counts(ProjectSubmission),
                    "executions": _counts(AgentExecution),
                    "credentials": _counts(VerifiableCredential),
                },
                "llm_provider": settings.LLM_PROVIDER,
                "ml_metrics": ml,
            }
        )
