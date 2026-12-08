from django.conf import settings
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import IsReviewer
from credentials.models import CredentialStatus, VerifiableCredential
from credentials.serializers import (
    CredentialSerializer,
    HolderCredentialSerializer,
    VerifyRequestSerializer,
)


def credentials_visible_to(user):
    if not getattr(user, "is_authenticated", False):
        return VerifiableCredential.objects.none()
    qs = VerifiableCredential.objects.select_related("receipt", "student__user")
    if user.role == Role.STUDENT:
        return qs.filter(student__user=user)
    return qs.filter(status=CredentialStatus.ISSUED) if user.role == Role.EMPLOYER else qs


class CredentialListView(generics.ListAPIView):
    def get_queryset(self):
        return credentials_visible_to(self.request.user)

    def get_serializer_class(self):
        if getattr(self.request.user, "role", None) == Role.STUDENT:
            return HolderCredentialSerializer
        return CredentialSerializer


class CredentialDetailView(generics.RetrieveAPIView):
    lookup_field = "credential_id"
    lookup_value_regex = "[^/]+"

    def get_object(self):
        return get_object_or_404(
            credentials_visible_to(self.request.user), credential_id=self.kwargs["credential_id"]
        )

    def get_serializer_class(self):
        if getattr(self.request.user, "role", None) == Role.STUDENT:
            return HolderCredentialSerializer
        return CredentialSerializer


# --- public verification & DID resolution ----------------------------------------------------


def registry_factory(with_signer: bool):
    from blockchain.client import RegistryClient

    return RegistryClient.from_env(with_signer=False)  # verification never needs the key


class CredentialVerifyView(APIView):
    """Anyone (e.g. an employer) can verify a credential shared by its holder."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(request=VerifyRequestSerializer, responses={200: OpenApiResponse()})
    def post(self, request):
        from skills.credential_minter import verify_credential

        body = VerifyRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            result = verify_credential(
                body.validated_data["credential"], body.validated_data["salt"], registry_factory
            )
        except Exception as exc:  # noqa: BLE001 - deployment file missing etc.
            return Response(
                {"valid": False, "errors": [f"verifier unavailable: {type(exc).__name__}"]},
                status=503,
            )
        return Response(result.model_dump())


class CredentialRevokeView(APIView):
    """Reviewer revokes an issued credential on-chain via SkillGraphMCP and updates DB status."""

    permission_classes = [IsReviewer]

    @extend_schema(responses={200: OpenApiResponse()})
    def post(self, request, credential_id: str):
        import os

        from agent.mcp_client import McpToolClient, McpToolError, http_session_factory
        from workflows import webhooks

        cred = get_object_or_404(VerifiableCredential, credential_id=credential_id)
        if cred.status == CredentialStatus.REVOKED:
            return Response({"detail": "credential already revoked"}, status=400)
        token = os.environ.get("MCP_AUTH_TOKEN", "").strip() or None
        mcp_client = McpToolClient(
            http_session_factory(settings.MCP_SERVER_URL, auth_token=token), "streamable-http"
        )
        try:
            payload, _ = mcp_client.call_tool(
                "revoke_verifiable_credential", {"commitment": cred.commitment}
            )
        except (McpToolError, Exception) as exc:  # noqa: BLE001
            return Response({"detail": f"revocation failed: {exc}"}, status=503)
        tx_hash = payload["receipt"]["tx_hash"]
        cred.status = CredentialStatus.REVOKED
        cred.save(update_fields=["status"])
        webhooks.notify(
            "credential.revoked",
            {"credential_id": cred.credential_id, "tx_hash": tx_hash},
        )
        return Response(
            {
                "credential_id": cred.credential_id,
                "status": cred.status,
                "tx_hash": tx_hash,
            }
        )


class DidResolveView(APIView):
    """Resolve the issuer's did:pkh or report a did:tuniskill subject (pseudonymous)."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(responses={200: OpenApiResponse()})
    def get(self, request, did: str):
        from skills import vc

        if vc.DID_PKH.match(did):
            return Response(vc.did_document(did))
        if vc.DID_TUNISKILL.match(did):
            count = VerifiableCredential.objects.filter(
                subject_did=did, status=CredentialStatus.ISSUED
            ).count()
            return Response(
                {
                    "id": did,
                    "method": "tuniskill (local demonstration method, not registered)",
                    "issued_credentials": count,
                    "note": "Subject DIDs are pseudonymous; no personal data is resolvable.",
                    "chain_id": settings.CHAIN_ID,
                }
            )
        return Response({"detail": "unsupported DID method"}, status=404)
