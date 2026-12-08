import secrets

from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    STUDENT = "STUDENT", "Student"
    EMPLOYER = "EMPLOYER", "Employer"
    REVIEWER = "REVIEWER", "Reviewer"
    AGENT_SERVICE = "AGENT_SERVICE", "Agent service"


SELF_REGISTRABLE_ROLES = (Role.STUDENT, Role.EMPLOYER)


def new_subject_did() -> str:
    """Local demo DID method (docs/credential-model.md); random, never derived from PII."""
    return f"did:tuniskill:{secrets.token_hex(16)}"


class User(AbstractUser):
    email = models.EmailField(unique=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT)

    class Meta:
        indexes = [models.Index(fields=["role"], name="user_role_idx")]
        constraints = [
            models.CheckConstraint(condition=models.Q(role__in=Role.values), name="user_role_valid")
        ]

    @property
    def is_student(self) -> bool:
        return self.role == Role.STUDENT

    @property
    def is_employer(self) -> bool:
        return self.role == Role.EMPLOYER

    @property
    def is_reviewer(self) -> bool:
        return self.role == Role.REVIEWER

    @property
    def is_agent_service(self) -> bool:
        return self.role == Role.AGENT_SERVICE


class StudentProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student_profile")
    did = models.CharField(max_length=80, unique=True, default=new_subject_did)
    university = models.CharField(max_length=160, blank=True)
    program = models.CharField(max_length=160, blank=True)
    graduation_year = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(did__startswith="did:tuniskill:"), name="student_did_method"
            ),
            models.CheckConstraint(
                condition=models.Q(graduation_year__isnull=True)
                | models.Q(graduation_year__gte=2000, graduation_year__lte=2100),
                name="student_graduation_year_range",
            ),
        ]

    def __str__(self) -> str:
        return f"StudentProfile({self.did})"


class Market(models.TextChoices):
    TUNISIA = "TN", "Tunisia"
    EUROPE = "EU", "European Union"


class EmployerProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="employer_profile")
    company_name = models.CharField(max_length=160)
    sector = models.CharField(max_length=120, blank=True)
    market = models.CharField(max_length=2, choices=Market.choices, default=Market.TUNISIA)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["market"], name="employer_market_idx")]

    def __str__(self) -> str:
        return self.company_name
