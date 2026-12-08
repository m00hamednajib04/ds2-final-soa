"""W3CVerifiableCredentialMinterSkill — eligibility, VC preparation, signing, chain anchoring."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from eth_account import Account
from pydantic import Field

from blockchain.client import ChainError, RegistryClient, schema_hash
from skills import vc
from skills.base import Skill, SkillError, StrictModel
from skills.models import Alignment, CompetencyScore, TestSummary

MIN_COMPETENCIES_AT_LEVEL_2 = 3


class EvaluationEvidence(StrictModel):
    analyzer_version: str
    taxonomy_version: str
    dataset_version: str
    report_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    syntax_errors: int = Field(ge=0)
    high_security_findings: int = Field(ge=0)
    tests: TestSummary


class Approval(StrictModel):
    decision: Literal["APPROVE", "REJECT"]
    reviewer_ref: str = Field(min_length=1, max_length=64)  # pseudonymous reviewer id


class CredentialRequest(StrictModel):
    subject_did: str = Field(pattern=r"^did:tuniskill:[0-9a-f]{32}$")
    competencies: list[CompetencyScore]
    alignments: list[Alignment]
    evidence: EvaluationEvidence


class IssueRequest(CredentialRequest):
    approval: Approval


class EligibilityCheck(StrictModel):
    rule: str
    passed: bool
    detail: str


class PrepareOutput(StrictModel):
    eligible: bool
    checks: list[EligibilityCheck]
    issuer_did: str
    unsigned_credential: dict | None


class IssueOutput(StrictModel):
    credential: dict
    salt: str
    commitment: str
    receipt: dict
    onchain: dict


class VerifyOutput(StrictModel):
    valid: bool
    structure_valid: bool
    signature_valid: bool
    commitment: str | None
    onchain: dict | None
    errors: list[str]


def eligibility(request: CredentialRequest) -> list[EligibilityCheck]:
    ev = request.evidence
    strong = [c.code for c in request.competencies if c.level >= 2]
    return [
        EligibilityCheck(
            rule="no_syntax_errors",
            passed=ev.syntax_errors == 0,
            detail=f"{ev.syntax_errors} file(s) with syntax errors",
        ),
        EligibilityCheck(
            rule="no_high_security_findings",
            passed=ev.high_security_findings == 0,
            detail=f"{ev.high_security_findings} HIGH severity security finding(s)",
        ),
        EligibilityCheck(
            rule="tests_pass",
            passed=ev.tests.status == "PASSED" and ev.tests.collected > 0,
            detail=f"tests {ev.tests.status}: {ev.tests.passed}/{ev.tests.collected} passed",
        ),
        EligibilityCheck(
            rule="min_competencies",
            passed=len(strong) >= MIN_COMPETENCIES_AT_LEVEL_2,
            detail=f"{len(strong)} competencies at level >= 2 ({', '.join(strong) or 'none'}); "
            f"{MIN_COMPETENCIES_AT_LEVEL_2} required",
        ),
    ]


class W3CVerifiableCredentialMinterSkill(Skill[CredentialRequest, PrepareOutput]):
    name = "W3CVerifiableCredentialMinterSkill"
    description = (
        "Checks issuance eligibility, prepares a VC-Data-Model-2.0-shaped credential, signs it "
        "with the issuer key (did:pkh), anchors a salted commitment on the Anvil registry and "
        "verifies credentials independently."
    )
    input_model = CredentialRequest
    output_model = PrepareOutput

    def __init__(self, registry_factory: Callable[[bool], RegistryClient], issuer_key: str):
        self.registry_factory = registry_factory
        self.issuer_key = issuer_key

    def _issuer(self, chain_id: int) -> str:
        return vc.issuer_did(Account.from_key(self.issuer_key).address, chain_id)

    def _draft(self, req: CredentialRequest, registry: RegistryClient) -> dict:
        ev = req.evidence
        return vc.build_credential(
            issuer=self._issuer(registry.chain_id),
            subject_did=req.subject_did,
            competencies=[c.model_dump() for c in req.competencies],
            alignments=[a.model_dump() for a in req.alignments],
            evaluation={
                "analyzerVersion": ev.analyzer_version,
                "taxonomyVersion": ev.taxonomy_version,
                "jobDatasetVersion": ev.dataset_version,
                "reportDigest": ev.report_digest,
                "testsPassed": ev.tests.passed,
            },
            registry={"chain_id": registry.chain_id, "address": registry.address},
        )

    # prepare (no signature, no transaction)
    def execute(self, data: CredentialRequest) -> dict:
        checks = eligibility(data)
        eligible = all(c.passed for c in checks)
        try:
            registry = self.registry_factory(False)
        except ChainError as exc:
            raise SkillError(f"credential registry unavailable: {exc}") from exc
        return {
            "eligible": eligible,
            "checks": checks,
            "issuer_did": self._issuer(registry.chain_id),
            "unsigned_credential": self._draft(data, registry) if eligible else None,
        }

    def issue(self, payload: IssueRequest | dict) -> IssueOutput:
        req = payload if isinstance(payload, IssueRequest) else IssueRequest.model_validate(payload)
        if req.approval.decision != "APPROVE":
            raise SkillError("issuance requires an APPROVE decision from a reviewer")
        failed = [c.rule for c in eligibility(req) if not c.passed]
        if failed:
            raise SkillError(f"not eligible: {', '.join(failed)}")
        try:
            registry = self.registry_factory(True)
            credential = vc.sign_credential(self._draft(req, registry), self.issuer_key)
            errors = vc.validate_structure(credential)
            if errors:
                raise SkillError(f"credential failed structural validation: {errors}")
            salt = vc.new_salt()
            commitment = vc.commitment(credential, salt)
            receipt = registry.anchor(commitment, schema_hash())
            onchain = registry.verify(commitment)
        except ChainError as exc:
            raise SkillError(f"anchoring failed: {exc}") from exc
        return IssueOutput(
            credential=credential,
            salt=salt,
            commitment=commitment,
            receipt=receipt,
            onchain=onchain,
        )

    def verify(self, credential: dict, salt: str) -> VerifyOutput:
        return verify_credential(credential, salt, self.registry_factory)

    def revoke(self, commitment: str) -> dict:
        if not commitment or not commitment.startswith("0x") or len(commitment) != 66:
            raise SkillError("commitment must be a 0x-prefixed 32-byte hex string")
        try:
            registry = self.registry_factory(True)
            receipt = registry.revoke(commitment)
            onchain = registry.verify(commitment)
        except ChainError as exc:
            raise SkillError(f"revocation failed: {exc}") from exc
        return {"commitment": commitment, "receipt": receipt, "onchain": onchain}


def verify_credential(
    credential: dict, salt: str, registry_factory: Callable[[bool], RegistryClient]
) -> VerifyOutput:
    """Independent verification: structure, issuer signature, commitment, on-chain status."""
    result = vc.verify_offchain(credential, salt)
    onchain = None
    errors = list(result["errors"])
    if result["commitment"] and result["structure_valid"]:
        try:
            status = credential.get("credentialStatus", {})
            registry = registry_factory(False)
            if str(status.get("registry", "")).lower() != registry.address.lower():
                errors.append("credential references a different registry")
            onchain = registry.verify(result["commitment"])
        except ChainError as exc:
            errors.append(f"chain unavailable: {exc}")
    if onchain is not None:
        if not onchain["exists"]:
            errors.append("commitment not found on-chain (tampered credential or wrong salt)")
        elif onchain["revoked"]:
            errors.append("credential has been revoked")
        elif result["signer"] and onchain["issuer"].lower() != result["signer"].lower():
            errors.append("on-chain issuer differs from credential signer")
    valid = (
        result["structure_valid"]
        and result["signature_valid"]
        and bool(onchain and onchain["exists"] and not onchain["revoked"])
        and not errors
    )
    return VerifyOutput(
        valid=valid,
        structure_valid=result["structure_valid"],
        signature_valid=result["signature_valid"],
        commitment=result["commitment"],
        onchain=onchain,
        errors=errors,
    )
