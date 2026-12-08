from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from competencies.models import CompetencyAssessment, JobAlignment, SkillGap
from submissions.models import ArchitectureFinding, EvaluationRun, MentorFeedback, ProjectSubmission
from submissions.validators import validate_git_ref, validate_repository_url
from workflows.models import DefenseQuestion


class SubmissionCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=160)
    repository_url = serializers.CharField(required=False, allow_blank=True, max_length=300)
    git_ref = serializers.CharField(required=False, allow_blank=True, max_length=100)
    archive = serializers.FileField(required=False)

    def validate(self, attrs):
        url, archive = attrs.get("repository_url"), attrs.get("archive")
        if bool(url) == bool(archive):
            raise serializers.ValidationError("Provide exactly one of repository_url or archive.")
        try:
            if url:
                attrs["repository_url"] = validate_repository_url(url)
            attrs["git_ref"] = validate_git_ref(attrs.get("git_ref", ""))
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"repository_url": exc.messages}) from exc
        return attrs


class EvaluationRunSummarySerializer(serializers.ModelSerializer):
    execution_id = serializers.IntegerField(source="execution.id", read_only=True)

    class Meta:
        model = EvaluationRun
        fields = [
            "id",
            "attempt",
            "status",
            "execution_id",
            "archive_sha256",
            "report_digest",
            "started_at",
            "finished_at",
            "error",
        ]


class SubmissionSerializer(serializers.ModelSerializer):
    student_did = serializers.CharField(source="student.did", read_only=True)
    evaluation_runs = EvaluationRunSummarySerializer(many=True, read_only=True)

    class Meta:
        model = ProjectSubmission
        fields = [
            "public_id",
            "title",
            "student_did",
            "source_type",
            "repository_url",
            "git_ref",
            "archive_sha256",
            "status",
            "created_at",
            "evaluation_runs",
        ]


class FindingSerializer(serializers.ModelSerializer):
    class Meta:
        model = ArchitectureFinding
        exclude = ["evaluation_run"]


class AssessmentSerializer(serializers.ModelSerializer):
    competency = serializers.CharField(source="competency.code")
    competency_name = serializers.CharField(source="competency.name")

    class Meta:
        model = CompetencyAssessment
        fields = ["competency", "competency_name", "score", "level", "explanation"]


class AlignmentSerializer(serializers.ModelSerializer):
    job_profile = serializers.CharField(source="job_profile.code")
    title = serializers.CharField(source="job_profile.title")
    market = serializers.CharField(source="job_profile.market")

    class Meta:
        model = JobAlignment
        fields = [
            "job_profile",
            "title",
            "market",
            "alignment_score",
            "covered_requirements",
            "total_requirements",
        ]


class SkillGapSerializer(serializers.ModelSerializer):
    job_profile = serializers.CharField(source="job_profile.code")
    competency = serializers.CharField(source="competency.code")

    class Meta:
        model = SkillGap
        fields = [
            "job_profile",
            "competency",
            "required_level",
            "demonstrated_level",
            "severity",
            "priority",
            "explanation",
            "recommendations",
        ]


class DefenseQuestionSerializer(serializers.ModelSerializer):
    competency = serializers.CharField(source="competency.code", default=None)

    class Meta:
        model = DefenseQuestion
        fields = ["order", "competency", "question", "rationale", "evidence_ref", "source"]


class MentorFeedbackSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="author.username", read_only=True)

    class Meta:
        model = MentorFeedback
        fields = ["id", "author", "rating", "comment", "created_at"]
        read_only_fields = ["id", "author", "created_at"]


class EvaluationReportSerializer(serializers.ModelSerializer):
    submission = serializers.UUIDField(source="submission.public_id")
    findings = FindingSerializer(many=True)
    assessments = AssessmentSerializer(many=True)
    alignments = AlignmentSerializer(many=True)
    skill_gaps = SkillGapSerializer(many=True)
    defense_questions = serializers.SerializerMethodField()
    execution_id = serializers.IntegerField(source="execution.id", default=None)
    credential_id = serializers.SerializerMethodField()
    learning_plan = serializers.SerializerMethodField()
    grpc_trace = serializers.SerializerMethodField()
    feedback = serializers.SerializerMethodField()

    class Meta:
        model = EvaluationRun
        fields = [
            "id",
            "submission",
            "attempt",
            "status",
            "analyzer_version",
            "taxonomy_version",
            "dataset_version",
            "archive_sha256",
            "report_digest",
            "metrics",
            "test_summary",
            "anomaly",
            "error",
            "started_at",
            "finished_at",
            "execution_id",
            "credential_id",
            "findings",
            "assessments",
            "alignments",
            "skill_gaps",
            "defense_questions",
            "learning_plan",
            "grpc_trace",
            "feedback",
        ]

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_learning_plan(self, run) -> list:
        return run.report.get("learning_plan", [])

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_grpc_trace(self, run) -> list:
        return run.report.get("grpc_trace", [])

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_feedback(self, run) -> list:
        return MentorFeedbackSerializer(run.feedback.all(), many=True).data

    @extend_schema_field(DefenseQuestionSerializer(many=True))
    def get_defense_questions(self, run):
        execution = getattr(run, "execution", None)
        if execution is None:
            return []
        return DefenseQuestionSerializer(execution.defense_questions.all(), many=True).data

    def get_credential_id(self, run) -> str | None:
        credential = getattr(run, "credential", None)
        return credential.credential_id if credential else None
