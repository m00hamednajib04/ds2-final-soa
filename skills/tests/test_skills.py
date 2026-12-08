import base64
import os

import pytest
from pydantic import ValidationError

from evaluator.client import EvaluatorClient
from skills.ast_architecture_auditor import PythonASTArchitectureAuditorSkill
from skills.base import SkillError
from skills.competency_engine import score_competencies
from skills.credential_minter import W3CVerifiableCredentialMinterSkill
from skills.job_market import align_profiles
from skills.job_market_analyzer import JobMarketSkillGapAnalyzerSkill
from tests.fixtures import zip_repository

SUBJECT = "did:tuniskill:" + "a" * 32


# ---------------------------------------------------------------- auditor (real gRPC)
def test_auditor_runs_over_grpc_and_scores_competencies(evaluator_target):
    skill = PythonASTArchitectureAuditorSkill(EvaluatorClient(evaluator_target))
    archive = base64.b64encode(zip_repository("vulnerable_app")).decode()
    out = skill.run({"submission_ref": "s-1", "archive_b64": archive, "run_tests": False})
    assert [t["rpc"] for t in out.grpc_trace][0] == "SubmitEvaluation"
    assert out.severity_counts["HIGH"] >= 5
    assert {c.code for c in out.competencies} >= {"PY_CORE", "SECURITY", "TESTING"}
    assert any(f.rule_id == "TSK-S108" for f in out.findings)


def test_auditor_input_validation(evaluator_target):
    skill = PythonASTArchitectureAuditorSkill(EvaluatorClient(evaluator_target))
    with pytest.raises(ValidationError):
        skill.run({"submission_ref": "", "archive_b64": "AAAA"})
    with pytest.raises(ValidationError):
        skill.run({"submission_ref": "x", "archive_b64": "AAAA", "unexpected": 1})
    with pytest.raises(SkillError, match="base64"):
        skill.run({"submission_ref": "x", "archive_b64": "!!!not-base64!!!"})


def test_auditor_reports_evaluator_failure(evaluator_target):
    skill = PythonASTArchitectureAuditorSkill(EvaluatorClient(evaluator_target))
    with pytest.raises(SkillError, match="invalid archive"):
        skill.run({"submission_ref": "x", "archive_b64": base64.b64encode(b"PKxx").decode()})


# ---------------------------------------------------------------- gap analyzer
def test_gap_analyzer_builds_learning_plan(good_report):
    comps = score_competencies(good_report)["competencies"]
    out = JobMarketSkillGapAnalyzerSkill().run({"competencies": comps, "markets": ["TN"]})
    assert {a.market for a in out.alignments} == {"TN"}
    assert out.learning_plan, "the good fixture still has gaps (e.g. API_DEV)"
    first = out.learning_plan[0]
    assert first.total_priority == max(s.total_priority for s in out.learning_plan)
    assert first.actions and first.affected_profiles


def test_gap_analyzer_rejects_unknown_profile(good_report):
    comps = score_competencies(good_report)["competencies"]
    with pytest.raises(SkillError, match="unknown job profiles"):
        JobMarketSkillGapAnalyzerSkill().run({"competencies": comps, "profile_codes": ["NOPE"]})
    with pytest.raises(ValidationError):
        JobMarketSkillGapAnalyzerSkill().run({"competencies": []})


# ---------------------------------------------------------------- minter (real Anvil)
def _request(report, approve=True):
    comps = score_competencies(report)["competencies"]
    m = report["metrics"]
    return {
        "subject_did": SUBJECT,
        "competencies": comps,
        "alignments": align_profiles(comps)["alignments"],
        "evidence": {
            "analyzer_version": report["analyzer_version"],
            "taxonomy_version": "1.0.0",
            "dataset_version": "1.0.0",
            "report_digest": report["report_digest"],
            "syntax_errors": int(m["syntax_errors"]),
            "high_security_findings": sum(
                f["severity"] == "HIGH" and f["category"] == "SECURITY" for f in report["findings"]
            ),
            "tests": report["tests"],
        },
        **({"approval": {"decision": "APPROVE" if approve else "REJECT", "reviewer_ref": "r-1"}}),
    }


@pytest.fixture
def minter(registry_factory):
    return W3CVerifiableCredentialMinterSkill(registry_factory, os.environ["ISSUER_PRIVATE_KEY"])


@pytest.mark.integration
def test_eligibility_rules(minter, good_report, vulnerable_report):
    good = _request(good_report)
    good.pop("approval")
    prepared = minter.run(good)
    assert prepared.eligible and prepared.unsigned_credential["issuer"]["id"] == prepared.issuer_did
    bad = _request(vulnerable_report)
    bad.pop("approval")
    rejected = minter.run(bad)
    failed = {c.rule for c in rejected.checks if not c.passed}
    assert not rejected.eligible and rejected.unsigned_credential is None
    assert {"no_syntax_errors", "no_high_security_findings", "tests_pass"} <= failed


@pytest.mark.integration
def test_issue_anchor_and_verify_on_chain(minter, good_report, registry_factory):
    issued = minter.issue(_request(good_report))
    assert issued.receipt["status"] == 1 and issued.receipt["tx_hash"].startswith("0x")
    assert issued.onchain["exists"] and not issued.onchain["revoked"]
    verdict = minter.verify(issued.credential, issued.salt)
    assert verdict.valid, verdict.errors
    # Privacy: the transaction calldata is exactly selector + commitment + schema hash.
    calldata = registry_factory(False).transaction_input(issued.receipt["tx_hash"])
    assert len(calldata) == 2 + 8 + 64 + 64
    assert issued.commitment[2:] in calldata
    assert SUBJECT.split(":")[-1] not in calldata
    # Duplicate issuance of the same commitment is refused by the contract client.
    from blockchain.client import ChainError

    with pytest.raises(ChainError):
        registry_factory(True).anchor(issued.commitment)


@pytest.mark.integration
def test_tampering_wrong_salt_and_revocation_detected(minter, good_report, registry_factory):
    issued = minter.issue(_request(good_report))
    tampered = {
        **issued.credential,
        "credentialSubject": {**issued.credential["credentialSubject"], "competencies": []},
    }
    assert not minter.verify(tampered, issued.salt).valid
    wrong_salt = minter.verify(issued.credential, "0x" + "00" * 32)
    assert not wrong_salt.valid and wrong_salt.signature_valid
    registry_factory(True).revoke(issued.commitment)
    revoked = minter.verify(issued.credential, issued.salt)
    assert not revoked.valid and "revoked" in " ".join(revoked.errors)


@pytest.mark.integration
def test_issue_refuses_rejection_and_ineligible(minter, good_report, vulnerable_report):
    with pytest.raises(SkillError, match="APPROVE"):
        minter.issue(_request(good_report, approve=False))
    with pytest.raises(SkillError, match="not eligible"):
        minter.issue(_request(vulnerable_report))
