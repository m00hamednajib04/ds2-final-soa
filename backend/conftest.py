import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import EmployerProfile, Role, StudentProfile, User


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def make_user(db):
    counter = {"n": 0}

    def _make(role: str = Role.STUDENT, **extra) -> User:
        counter["n"] += 1
        n = counter["n"]
        user = User.objects.create_user(
            username=extra.pop("username", f"{role.lower()}{n}"),
            email=extra.pop("email", f"{role.lower()}{n}@example.test"),
            password=extra.pop("password", "S3cure-pass-123"),
            role=role,
        )
        if role == Role.STUDENT:
            StudentProfile.objects.create(user=user, university="ESPRIT", program="DS2")
        elif role == Role.EMPLOYER:
            EmployerProfile.objects.create(user=user, company_name=f"Company {n}")
        return user

    return _make


@pytest.fixture
def client_for(make_user):
    def _client(role: str = Role.STUDENT, user: User | None = None) -> APIClient:
        user = user or make_user(role)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
        client.user = user
        return client

    return _client


@pytest.fixture(autouse=True)
def _fast_and_isolated(settings, tmp_path):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.GIT_ALLOWED_HOSTS = ["github.com", "gitlab.com"]


def build_zip(files: dict[str, str | bytes]) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


@pytest.fixture
def zip_bytes():
    return build_zip


@pytest.fixture
def seeded_taxonomy(db):
    from django.core.management import call_command

    call_command("load_competency_dataset", stdout=open(__import__("os").devnull, "w"))  # noqa: SIM115


@pytest.fixture
def completed_run(make_user, seeded_taxonomy):
    """A fully evaluated run (as the worker would persist it), awaiting reviewer approval."""
    from decimal import Decimal

    from django.utils import timezone

    from competencies.models import (
        Competency,
        CompetencyAssessment,
        JobAlignment,
        JobMarketProfile,
        SkillGap,
    )
    from submissions.models import ArchitectureFinding, RunStatus, SubmissionStatus
    from submissions.services import create_submission
    from workflows.models import ApprovalStatus, DefenseQuestion, ExecutionStatus

    def _make(student_user=None):
        student_user = student_user or make_user(Role.STUDENT)
        sub = create_submission(
            student_user.student_profile, title="Demo", repository_url="https://github.com/a/b"
        )
        sub.status = SubmissionStatus.AWAITING_APPROVAL
        sub.save()
        run = sub.evaluation_runs.get()
        now = timezone.now()
        run.status, run.started_at, run.finished_at = RunStatus.COMPLETED, now, now
        run.metrics = {"loc": 120}
        run.save()
        ArchitectureFinding.objects.create(
            evaluation_run=run,
            rule_id="TSK-S102",
            category="SECURITY",
            severity="HIGH",
            file_path="app.py",
            line=3,
            description="eval() call",
        )
        py = Competency.objects.get(code="PY_CORE")
        CompetencyAssessment.objects.create(
            evaluation_run=run, competency=py, score=Decimal("62.5"), level=3
        )
        profile = JobMarketProfile.objects.get(code="TN-JR-PY-BACKEND")
        JobAlignment.objects.create(
            evaluation_run=run,
            job_profile=profile,
            alignment_score=Decimal("55"),
            covered_requirements=3,
            total_requirements=7,
        )
        SkillGap.objects.create(
            evaluation_run=run,
            job_profile=profile,
            competency=Competency.objects.get(code="TESTING"),
            required_level=2,
            demonstrated_level=0,
            severity="MAJOR",
            priority=Decimal("0.3"),
            explanation="No tests",
        )
        execution = run.execution
        execution.status = ExecutionStatus.AWAITING_APPROVAL
        execution.approval_status = ApprovalStatus.PENDING
        execution.save()
        DefenseQuestion.objects.create(
            execution=execution, order=1, competency=py, question="Why eval?", source="FALLBACK"
        )
        return run

    return _make


@pytest.fixture
def issue_fake_credential():
    """Persist a credential row + receipt for a run (DB-level fixture, no chain involved)."""
    import uuid

    from django.utils import timezone

    from credentials.models import BlockchainReceipt, VerifiableCredential

    def _issue(run):
        cid = f"urn:uuid:{uuid.uuid4()}"
        cred = VerifiableCredential.objects.create(
            credential_id=cid,
            student=run.submission.student,
            evaluation_run=run,
            issuer_did="did:pkh:eip155:31337:0xabc",
            subject_did=run.submission.student.did,
            credential_type="TuniSkillCompetencyCredential",
            document={"id": cid},
            commitment="0x" + uuid.uuid4().hex * 2,
            salt="0x" + "cd" * 32,
            issued_at=timezone.now(),
        )
        BlockchainReceipt.objects.create(
            credential=cred,
            tx_hash="0x" + uuid.uuid4().hex * 2,
            block_number=5,
            chain_id=31337,
            contract_address="0x" + "00" * 20,
            gas_used=50000,
            status=1,
        )
        return cred

    return _issue
