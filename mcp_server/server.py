"""SkillGraphMCP server (FastMCP).

Resources: skillgraph://competencies, skillgraph://job-profiles, skillgraph://job-profiles/{code},
           skillgraph://issuer/did-document
Tools:     audit_repository, analyze_skill_gaps, prepare_verifiable_credential,
           issue_verifiable_credential, verify_credential

Run:  python -m mcp_server.server --transport streamable-http   (port 8765, path /mcp)
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import sys
from pathlib import Path
from typing import Any, Literal

from eth_account import Account
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from config.env import env_list, load_dotenv  # noqa: E402
from mcp_server.skillset import SkillSet  # noqa: E402
from skills import vc  # noqa: E402
from skills.base import SkillError  # noqa: E402
from skills.datasets import load_job_profiles, load_taxonomy  # noqa: E402

INSTRUCTIONS = (
    "SkillGraphMCP audits student Python repositories (via the isolated gRPC evaluator), maps "
    "evidence to competencies, compares them with Tunisian/EU job profiles and issues "
    "verifiable micro-credentials anchored on a local chain. Issuance requires a reviewer "
    "APPROVE decision."
)


def _guard(fn, *args, **kwargs) -> dict[str, Any]:
    """Convert skill/validation errors into MCP tool errors with safe messages."""
    try:
        result = fn(*args, **kwargs)
    except ValidationError as exc:
        raise ToolError(f"invalid input: {exc.errors(include_url=False)}") from exc
    except SkillError as exc:
        raise ToolError(str(exc)) from exc
    return result.model_dump(mode="json")


def create_server(skills: SkillSet | None = None, **settings: Any) -> FastMCP:
    load_dotenv()
    state: dict[str, SkillSet] = {}

    def get_skills() -> SkillSet:
        if "skills" not in state:
            state["skills"] = skills or SkillSet.from_env()
        return state["skills"]

    allowed = env_list("MCP_ALLOWED_HOSTS", "localhost:*,127.0.0.1:*,mcp:*")
    mcp = FastMCP(
        "SkillGraphMCP",
        instructions=INSTRUCTIONS,
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=allowed,
            allowed_origins=[f"http://{h}" for h in allowed],
        ),
        **settings,
    )

    # ------------------------------------------------------------------ resources
    @mcp.resource(
        "skillgraph://competencies",
        name="competency-taxonomy",
        description="Versioned competency taxonomy with evidence signals and weights.",
        mime_type="application/json",
    )
    def competencies() -> dict:
        return load_taxonomy().model_dump()

    @mcp.resource(
        "skillgraph://job-profiles",
        name="job-profiles",
        description="Synthetic representative Tunisian (TN) and EU job profiles (not statistics).",
        mime_type="application/json",
    )
    def job_profiles() -> dict:
        return load_job_profiles().model_dump()

    @mcp.resource(
        "skillgraph://job-profiles/{code}",
        name="job-profile",
        description="One job profile with its competency requirements.",
        mime_type="application/json",
    )
    def job_profile(code: str) -> dict:
        for profile in load_job_profiles().profiles:
            if profile.code == code:
                return profile.model_dump()
        raise ValueError(f"unknown job profile {code}")

    @mcp.resource(
        "skillgraph://issuer/did-document",
        name="issuer-did-document",
        description="DID document (did:pkh) of the credential issuer.",
        mime_type="application/json",
    )
    def issuer_did_document() -> dict:
        address = Account.from_key(os.environ["ISSUER_PRIVATE_KEY"]).address
        return vc.did_document(vc.issuer_did(address, int(os.environ.get("CHAIN_ID", "31337"))))

    # ------------------------------------------------------------------ tools
    @mcp.tool(
        description="Audit a repository ZIP (base64) through the isolated gRPC evaluator: AST "
        "architecture, complexity, security patterns, sandboxed tests, competency scores."
    )
    def audit_repository(submission_ref: str, archive_b64: str, run_tests: bool = True) -> dict:
        return _guard(
            get_skills().auditor.run,
            {"submission_ref": submission_ref, "archive_b64": archive_b64, "run_tests": run_tests},
        )

    @mcp.tool(
        description="Compare competency scores with job profiles; returns alignment scores, "
        "explained skill gaps and a prioritised learning plan."
    )
    def analyze_skill_gaps(
        competencies: list[dict],
        markets: list[Literal["TN", "EU"]] | None = None,
        profile_codes: list[str] | None = None,
    ) -> dict:
        return _guard(
            get_skills().analyzer.run,
            {"competencies": competencies, "markets": markets, "profile_codes": profile_codes},
        )

    @mcp.tool(description="Check issuance eligibility and prepare an unsigned VC (no transaction).")
    def prepare_verifiable_credential(
        subject_did: str, competencies: list[dict], alignments: list[dict], evidence: dict
    ) -> dict:
        return _guard(
            get_skills().minter.run,
            {
                "subject_did": subject_did,
                "competencies": competencies,
                "alignments": alignments,
                "evidence": evidence,
            },
        )

    @mcp.tool(
        description="Sign the credential, anchor its salted commitment on-chain and return the "
        "credential, salt (holder secret), commitment and receipt. Requires approval=APPROVE."
    )
    def issue_verifiable_credential(
        subject_did: str,
        competencies: list[dict],
        alignments: list[dict],
        evidence: dict,
        approval: dict,
    ) -> dict:
        return _guard(
            get_skills().minter.issue,
            {
                "subject_did": subject_did,
                "competencies": competencies,
                "alignments": alignments,
                "evidence": evidence,
                "approval": approval,
            },
        )

    @mcp.tool(description="Independently verify a credential + salt (signature and chain).")
    def verify_credential(credential: dict, salt: str) -> dict:
        return _guard(get_skills().minter.verify, credential, salt)

    @mcp.tool(
        description="Revoke an anchored credential commitment on-chain (issuer key required)."
    )
    def revoke_verifiable_credential(commitment: str) -> dict:
        try:
            return get_skills().minter.revoke(commitment)
        except SkillError as exc:
            raise ToolError(str(exc)) from exc

    return mcp


class _BearerAuthMiddleware:
    """Enforces Authorization: Bearer <MCP_AUTH_TOKEN> on streamable-http MCP requests."""

    def __init__(self, app, token: str):
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        auth = headers.get(b"authorization", b"")
        if not hmac.compare_digest(auth, self.expected):
            body = json.dumps({"error": "Unauthorized: valid MCP bearer token required"}).encode()
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)


def main() -> None:
    parser = argparse.ArgumentParser(description="SkillGraphMCP server")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default=os.environ.get("MCP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MCP_PORT", "8765")))
    args = parser.parse_args()
    server = create_server(host=args.host, port=args.port)
    token = os.environ.get("MCP_AUTH_TOKEN", "").strip()
    if args.transport == "streamable-http" and token:
        import uvicorn

        app = _BearerAuthMiddleware(server.streamable_http_app(), token)
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    else:
        server.run(transport=args.transport)


if __name__ == "__main__":
    main()
