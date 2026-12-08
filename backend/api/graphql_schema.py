"""GraphQL competency gateway (Strawberry + strawberry-django).

N+1 prevention: ``DjangoOptimizerExtension`` turns the requested selection set into
``select_related`` / ``prefetch_related`` calls, so nested lists are fetched in a fixed number
of queries regardless of how many students are returned (see test_graphql.py).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import strawberry
import strawberry_django
from strawberry import auto
from strawberry.extensions import MaxTokensLimiter, QueryDepthLimiter
from strawberry.types import Info
from strawberry_django.optimizer import DjangoOptimizerExtension

from accounts.models import Role, StudentProfile
from competencies import models as cm
from credentials import models as crm
from submissions import models as sm


@strawberry_django.type(cm.JobMarketProfile)
class JobProfileType:
    code: auto
    title: auto
    market: auto
    category: auto
    source_note: auto
    dataset_version: auto
    requirements: list[JobRequirementType]


@strawberry_django.type(cm.JobRequirement)
class JobRequirementType:
    required_level: auto
    weight: Decimal
    profile: JobProfileType
    competency: CompetencyType


@strawberry_django.type(cm.Competency)
class CompetencyType:
    code: auto
    name: auto
    area: auto
    description: auto
    taxonomy_version: auto
    requirements: list[JobRequirementType]


@strawberry_django.type(cm.CompetencyAssessment)
class AssessmentType:
    score: Decimal
    level: auto
    explanation: strawberry.scalars.JSON
    competency: CompetencyType


@strawberry_django.type(cm.JobAlignment)
class JobAlignmentType:
    alignment_score: Decimal
    covered_requirements: auto
    total_requirements: auto
    job_profile: JobProfileType


@strawberry_django.type(cm.SkillGap)
class SkillGapType:
    required_level: auto
    demonstrated_level: auto
    severity: auto
    priority: Decimal
    explanation: auto
    recommendations: strawberry.scalars.JSON
    competency: CompetencyType
    job_profile: JobProfileType


@strawberry_django.type(sm.EvaluationRun)
class EvaluationRunType:
    id: auto
    attempt: auto
    status: auto
    analyzer_version: auto
    taxonomy_version: auto
    report_digest: auto
    finished_at: datetime | None
    assessments: list[AssessmentType]
    alignments: list[JobAlignmentType]
    skill_gaps: list[SkillGapType]


@strawberry_django.type(crm.BlockchainReceipt)
class ReceiptType:
    tx_hash: auto
    block_number: int
    chain_id: auto
    contract_address: auto
    status: auto


@strawberry_django.type(crm.VerifiableCredential)
class CredentialType:
    credential_id: auto
    issuer_did: auto
    subject_did: auto
    credential_type: auto
    status: auto
    commitment: auto
    issued_at: datetime
    receipt: ReceiptType | None
    evaluation_run: EvaluationRunType


@strawberry_django.type(StudentProfile)
class StudentType:
    did: auto
    university: auto
    program: auto
    graduation_year: auto
    credentials: list[CredentialType]


def _user(info: Info):
    user = info.context.request.user
    if not getattr(user, "is_authenticated", False):
        raise PermissionError("Authentication required (Bearer JWT).")
    return user


def visible_students(user):
    qs = StudentProfile.objects.all().order_by("id")
    if user.role == Role.STUDENT:
        return qs.filter(user=user)
    if user.role == Role.EMPLOYER:
        return qs.filter(credentials__status=crm.CredentialStatus.ISSUED).distinct()
    return qs


@strawberry.type
class CredentialVerificationType:
    credential_id: str
    valid: bool
    structure_valid: bool
    signature_valid: bool
    commitment: str | None
    anchored: bool
    revoked: bool
    block_issued_at: int | None
    errors: list[str]


def _registry_factory(_with_signer: bool):
    from blockchain.client import RegistryClient

    return RegistryClient.from_env()


@strawberry.type
class Query:
    @strawberry_django.field
    def students(self, info: Info, competency: str | None = None) -> list[StudentType]:
        qs = visible_students(_user(info))
        if competency:
            qs = qs.filter(
                credentials__evaluation_run__assessments__competency__code=competency
            ).distinct()
        return qs

    @strawberry_django.field
    def student(self, info: Info, did: str) -> StudentType | None:
        return visible_students(_user(info)).filter(did=did).first()

    @strawberry.field
    def credential_verification(
        self, info: Info, credential_id: str
    ) -> CredentialVerificationType | None:
        """Re-verify a stored credential: VC structure, issuer signature, on-chain anchor."""
        from skills.credential_minter import verify_credential

        user = _user(info)
        qs = crm.VerifiableCredential.objects.filter(credential_id=credential_id)
        if user.role == Role.STUDENT:
            qs = qs.filter(student__user=user)
        elif user.role == Role.EMPLOYER:
            qs = qs.filter(status=crm.CredentialStatus.ISSUED)
        credential = qs.first()
        if credential is None:
            return None
        result = verify_credential(credential.document, credential.salt, _registry_factory)
        onchain = result.onchain or {}
        return CredentialVerificationType(
            credential_id=credential.credential_id,
            valid=result.valid,
            structure_valid=result.structure_valid,
            signature_valid=result.signature_valid,
            commitment=result.commitment,
            anchored=bool(onchain.get("exists")),
            revoked=bool(onchain.get("revoked")),
            block_issued_at=onchain.get("issued_at"),
            errors=result.errors,
        )

    @strawberry_django.field
    def competencies(self, info: Info) -> list[CompetencyType]:
        _user(info)
        return cm.Competency.objects.all()

    @strawberry_django.field
    def job_profiles(self, info: Info, market: str | None = None) -> list[JobProfileType]:
        _user(info)
        qs = cm.JobMarketProfile.objects.all()
        return qs.filter(market=market) if market else qs


schema = strawberry.Schema(
    query=Query,
    extensions=[
        QueryDepthLimiter(max_depth=7),
        MaxTokensLimiter(max_token_count=1200),
        DjangoOptimizerExtension,
    ],
)
