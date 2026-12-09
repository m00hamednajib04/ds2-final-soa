import pytest
from django.db import IntegrityError
from django.utils import timezone

from accounts.models import Role
from competencies.models import CompetencyAssessment, SkillGap
from credentials.models import BlockchainReceipt, VerifiableCredential
from submissions.models import MentorFeedback
from workflows.models import AgentExecution, ApprovalStatus, ExecutionStatus

pytestmark = pytest.mark.django_db


def test_report_contains_all_sections_and_respects_ownership(client_for, make_user, completed_run):
    owner = make_user(Role.STUDENT)
    run = completed_run(owner)
    url = f"/api/v1/evaluations/{run.id}/report/"
    resp = client_for(user=owner).get(url)
    assert resp.status_code == 200
    data = resp.data
    assert data["findings"][0]["rule_id"] == "TSK-S102"
    assert data["assessments"][0]["competency"] == "PY_CORE"
    assert data["alignments"][0]["job_profile"] == "TN-JR-PY-BACKEND"
    assert data["skill_gaps"][0]["severity"] == "MAJOR"
    assert data["defense_questions"][0]["source"] == "FALLBACK"
    assert client_for(Role.STUDENT).get(url).status_code == 404
    assert client_for(Role.EMPLOYER).get(url).status_code == 403
    assert client_for(Role.REVIEWER).get(url).status_code == 200


def test_mentor_feedback_reviewer_writes_owner_reads(client_for, make_user, completed_run):
    owner = make_user(Role.STUDENT)
    run = completed_run(owner)
    url = f"/api/v1/evaluations/{run.id}/feedback/"
    reviewer = client_for(Role.REVIEWER)
    resp = reviewer.post(url, {"rating": 4, "comment": "Solid structure"}, format="json")
    assert resp.status_code == 201
    assert reviewer.post(url, {"rating": 9, "comment": "x"}, format="json").status_code == 400
    assert client_for(user=owner).post(url, {"rating": 5, "comment": "me"}).status_code == 403
    listing = client_for(user=owner).get(url)
    assert listing.status_code == 200 and listing.data["count"] == 1
    assert client_for(Role.STUDENT).get(url).status_code == 404


def test_feedback_rating_constraint(completed_run, make_user):
    run = completed_run()
    with pytest.raises(IntegrityError):
        MentorFeedback.objects.create(
            evaluation_run=run, author=make_user(Role.REVIEWER), rating=0, comment="x"
        )


def test_approval_flow(client_for, completed_run):
    run = completed_run()
    execution = run.execution
    url = f"/api/v1/executions/{execution.id}/approval/"
    assert client_for(Role.STUDENT).post(url, {"decision": "APPROVE"}).status_code == 403
    assert client_for(Role.AGENT_SERVICE).post(url, {"decision": "APPROVE"}).status_code == 403
    reviewer = client_for(Role.REVIEWER)
    assert reviewer.post(url, {"decision": "MAYBE"}, format="json").status_code == 400
    resp = reviewer.post(url, {"decision": "APPROVE", "comment": "ok"}, format="json")
    assert resp.status_code == 200
    execution.refresh_from_db()
    assert execution.approval_status == ApprovalStatus.APPROVED
    assert execution.status == ExecutionStatus.RESUME_REQUESTED
    assert execution.approved_by == reviewer.user
    # a second decision is refused
    assert reviewer.post(url, {"decision": "REJECT"}, format="json").status_code == 400


def test_execution_listing_and_detail(client_for, make_user, completed_run):
    owner = make_user(Role.STUDENT)
    run = completed_run(owner)
    reviewer = client_for(Role.REVIEWER)
    listing = reviewer.get("/api/v1/executions/?status=AWAITING_APPROVAL")
    assert listing.status_code == 200 and listing.data["count"] == 1
    assert client_for(user=owner).get("/api/v1/executions/").status_code == 403
    detail = client_for(user=owner).get(f"/api/v1/executions/{run.execution.id}/")
    assert detail.status_code == 200 and detail.data["defense_questions"][0]["order"] == 1
    assert (
        client_for(Role.STUDENT).get(f"/api/v1/executions/{run.execution.id}/").status_code == 404
    )


def test_approved_decision_requires_reviewer_constraint(completed_run):
    run = completed_run()
    with pytest.raises(IntegrityError):
        AgentExecution.objects.filter(pk=run.execution.pk).update(
            approval_status=ApprovalStatus.APPROVED
        )


def test_oral_defense_respond_endpoint_respects_ownership_and_evaluates(
    client_for, make_user, completed_run
):
    owner = make_user(Role.STUDENT)
    run = completed_run(owner)
    url = f"/api/v1/evaluations/{run.id}/oral-defense/"

    assert client_for(Role.EMPLOYER).post(url, {"transcript": "hi"}, format="json").status_code == 403
    assert client_for(Role.STUDENT).post(url, {"transcript": "hi"}, format="json").status_code == 404
    assert client_for(user=owner).post(url, {}, format="json").status_code == 400

    resp = client_for(user=owner).post(
        url,
        {
            "question": "Explain PY_CORE findings in your project.",
            "transcript": (
                "Our PY_CORE module isolates validation errors and passes unit tests cleanly."
            ),
        },
        format="json",
    )
    assert resp.status_code == 200
    assert resp.data["evaluator_source"] == "FALLBACK"
    assert resp.data["stt_source"] == "TEXT_INPUT"
    assert 0 <= resp.data["score_0_100"] <= 100
    assert resp.data["verdict"] in {"PASS", "PARTIAL", "NEEDS_REVIEW"}
    assert resp.data["follow_up_question"].endswith("?")


def test_assessment_and_gap_constraints(completed_run):
    run = completed_run()
    with pytest.raises(IntegrityError):
        CompetencyAssessment.objects.filter(evaluation_run=run).update(score=101)


def test_gap_must_be_below_required(completed_run):
    run = completed_run()
    with pytest.raises(IntegrityError):
        SkillGap.objects.filter(evaluation_run=run).update(demonstrated_level=2)


def _issue(run):
    cred = VerifiableCredential.objects.create(
        credential_id="urn:uuid:11111111-2222-3333-4444-555555555555",
        student=run.submission.student,
        evaluation_run=run,
        issuer_did="did:pkh:eip155:31337:0xabc",
        subject_did=run.submission.student.did,
        credential_type="TuniSkillCompetencyCredential",
        document={"id": "urn:uuid:11111111-2222-3333-4444-555555555555"},
        commitment="0x" + "ab" * 32,
        salt="0x" + "cd" * 32,
        issued_at=timezone.now(),
    )
    BlockchainReceipt.objects.create(
        credential=cred,
        tx_hash="0x" + "12" * 32,
        block_number=5,
        chain_id=31337,
        contract_address="0x" + "00" * 20,
        gas_used=50000,
        status=1,
    )
    return cred


def test_credential_salt_only_visible_to_holder(client_for, make_user, completed_run):
    owner = make_user(Role.STUDENT)
    cred = _issue(completed_run(owner))
    mine = client_for(user=owner).get("/api/v1/credentials/")
    assert mine.data["count"] == 1 and mine.data["results"][0]["salt"] == cred.salt
    employer = client_for(Role.EMPLOYER).get("/api/v1/credentials/")
    assert employer.data["count"] == 1 and "salt" not in employer.data["results"][0]
    assert employer.data["results"][0]["receipt"]["tx_hash"] == cred.receipt.tx_hash
    detail = client_for(Role.EMPLOYER).get(f"/api/v1/credentials/{cred.credential_id}/")
    assert detail.status_code == 200 and "salt" not in detail.data
    assert client_for(Role.STUDENT).get("/api/v1/credentials/").data["count"] == 0


def test_talent_search_for_employers(client_for, completed_run):
    _issue(completed_run())
    completed_run()  # second student without credential is not listed
    employer = client_for(Role.EMPLOYER)
    resp = employer.get(
        "/api/v1/talent/?competency=PY_CORE&min_level=3&job_profile=TN-JR-PY-BACKEND"
    )
    assert resp.status_code == 200 and resp.data["count"] == 1
    hit = resp.data["results"][0]
    assert hit["competencies"]["PY_CORE"]["level"] == 3
    assert hit["job_alignment"]["TN-JR-PY-BACKEND"] == 55.0
    assert "email" not in hit and "username" not in hit
    assert employer.get("/api/v1/talent/?competency=PY_CORE&min_level=4").data["count"] == 0
    assert client_for(Role.STUDENT).get("/api/v1/talent/").status_code == 403


def test_catalog_endpoints(client_for, seeded_taxonomy):
    client = client_for(Role.EMPLOYER)
    comps = client.get("/api/v1/competencies/")
    assert comps.status_code == 200 and len(comps.data) == 9
    profiles = client.get("/api/v1/job-profiles/?market=TN")
    assert profiles.status_code == 200 and len(profiles.data) == 4
    assert all(p["market"] == "TN" for p in profiles.data)


def test_openapi_schema_available(api_client):
    resp = api_client.get("/api/schema/")
    assert resp.status_code == 200
