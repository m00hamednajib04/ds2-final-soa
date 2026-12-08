from django.db import models

from accounts.models import Market


class CompetencyArea(models.TextChoices):
    PROGRAMMING = "PROGRAMMING", "Programming"
    ENGINEERING = "ENGINEERING", "Engineering"
    DATA = "DATA", "Data"
    QUALITY = "QUALITY", "Quality"
    SECURITY = "SECURITY", "Security"
    OPERATIONS = "OPERATIONS", "Operations"
    AI = "AI", "Artificial intelligence"


class Competency(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=120)
    area = models.CharField(max_length=20, choices=CompetencyArea.choices)
    description = models.TextField()
    taxonomy_version = models.CharField(max_length=16)

    class Meta:
        ordering = ["code"]
        indexes = [models.Index(fields=["area"], name="competency_area_idx")]

    def __str__(self) -> str:
        return self.code


class JobCategory(models.TextChoices):
    BACKEND = "BACKEND", "Backend"
    WEB = "WEB", "Web"
    AI = "AI", "AI / ML"
    QUALITY = "QUALITY", "Quality"
    SECURITY = "SECURITY", "Security"
    GENERAL = "GENERAL", "General software engineering"


class JobMarketProfile(models.Model):
    code = models.CharField(max_length=40, unique=True)
    title = models.CharField(max_length=160)
    market = models.CharField(max_length=2, choices=Market.choices)
    category = models.CharField(max_length=20, choices=JobCategory.choices)
    isco_group = models.CharField(max_length=8, blank=True)
    source_note = models.TextField()
    dataset_version = models.CharField(max_length=16)
    competencies = models.ManyToManyField(
        Competency, through="JobRequirement", related_name="job_profiles"
    )

    class Meta:
        ordering = ["market", "code"]
        indexes = [models.Index(fields=["market", "category"], name="jobprofile_market_cat_idx")]

    def __str__(self) -> str:
        return self.code


class JobRequirement(models.Model):
    profile = models.ForeignKey(
        JobMarketProfile, on_delete=models.CASCADE, related_name="requirements"
    )
    competency = models.ForeignKey(
        Competency, on_delete=models.PROTECT, related_name="requirements"
    )
    required_level = models.PositiveSmallIntegerField()
    weight = models.DecimalField(max_digits=4, decimal_places=3)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "competency"], name="uniq_profile_competency"
            ),
            models.CheckConstraint(
                condition=models.Q(required_level__gte=1, required_level__lte=5),
                name="requirement_level_1_5",
            ),
            models.CheckConstraint(
                condition=models.Q(weight__gt=0, weight__lte=1), name="requirement_weight_0_1"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.profile_id}:{self.competency_id}>={self.required_level}"


class CompetencyAssessment(models.Model):
    """Measured competency score for one evaluation run (deterministic, explainable)."""

    evaluation_run = models.ForeignKey(
        "submissions.EvaluationRun", on_delete=models.CASCADE, related_name="assessments"
    )
    competency = models.ForeignKey(Competency, on_delete=models.PROTECT, related_name="assessments")
    score = models.DecimalField(max_digits=5, decimal_places=2)
    level = models.PositiveSmallIntegerField()
    explanation = models.JSONField(default=list)

    class Meta:
        ordering = ["competency__code"]
        constraints = [
            models.UniqueConstraint(
                fields=["evaluation_run", "competency"], name="uniq_run_competency"
            ),
            models.CheckConstraint(
                condition=models.Q(score__gte=0, score__lte=100), name="assessment_score_0_100"
            ),
            models.CheckConstraint(condition=models.Q(level__lte=5), name="assessment_level_0_5"),
        ]

    def __str__(self) -> str:
        return f"run {self.evaluation_run_id} {self.competency_id}={self.score}"


class JobAlignment(models.Model):
    evaluation_run = models.ForeignKey(
        "submissions.EvaluationRun", on_delete=models.CASCADE, related_name="alignments"
    )
    job_profile = models.ForeignKey(
        JobMarketProfile, on_delete=models.PROTECT, related_name="alignments"
    )
    alignment_score = models.DecimalField(max_digits=5, decimal_places=2)
    covered_requirements = models.PositiveSmallIntegerField()
    total_requirements = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["-alignment_score"]
        constraints = [
            models.UniqueConstraint(fields=["evaluation_run", "job_profile"], name="uniq_run_job"),
            models.CheckConstraint(
                condition=models.Q(alignment_score__gte=0, alignment_score__lte=100),
                name="alignment_score_0_100",
            ),
        ]

    def __str__(self) -> str:
        return f"run {self.evaluation_run_id} {self.job_profile_id}={self.alignment_score}"


class GapSeverity(models.TextChoices):
    MINOR = "MINOR", "Minor"
    MAJOR = "MAJOR", "Major"
    CRITICAL = "CRITICAL", "Critical"


class SkillGap(models.Model):
    evaluation_run = models.ForeignKey(
        "submissions.EvaluationRun", on_delete=models.CASCADE, related_name="skill_gaps"
    )
    job_profile = models.ForeignKey(
        JobMarketProfile, on_delete=models.PROTECT, related_name="skill_gaps"
    )
    competency = models.ForeignKey(Competency, on_delete=models.PROTECT, related_name="skill_gaps")
    required_level = models.PositiveSmallIntegerField()
    demonstrated_level = models.PositiveSmallIntegerField()
    severity = models.CharField(max_length=10, choices=GapSeverity.choices)
    priority = models.DecimalField(max_digits=5, decimal_places=3)
    explanation = models.TextField()
    recommendations = models.JSONField(default=list)

    class Meta:
        ordering = ["-priority"]
        indexes = [models.Index(fields=["evaluation_run", "severity"], name="gap_run_sev_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["evaluation_run", "job_profile", "competency"], name="uniq_gap"
            ),
            models.CheckConstraint(
                condition=models.Q(demonstrated_level__lt=models.F("required_level")),
                name="gap_demonstrated_below_required",
            ),
        ]

    def __str__(self) -> str:
        return f"run {self.evaluation_run_id} gap {self.competency_id} ({self.severity})"
