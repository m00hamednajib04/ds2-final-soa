from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import IsReviewer, IsReviewerOrAgent, roles
from submissions.models import EvaluationRun, ProjectSubmission
from submissions.serializers import (
    EvaluationReportSerializer,
    MentorFeedbackSerializer,
    SubmissionCreateSerializer,
    SubmissionSerializer,
)
from submissions.services import create_submission, enqueue_evaluation
from workflows.models import DefenseQuestion

CanSeeSubmissions = roles(Role.STUDENT, Role.REVIEWER, Role.AGENT_SERVICE)


def submissions_visible_to(user):
    qs = ProjectSubmission.objects.select_related("student").prefetch_related(
        Prefetch(
            "evaluation_runs",
            queryset=EvaluationRun.objects.select_related("execution").order_by("attempt"),
        )
    )
    if user.role == Role.STUDENT:
        return qs.filter(student__user=user)
    if user.role in (Role.REVIEWER, Role.AGENT_SERVICE):
        return qs
    return qs.none()


def runs_visible_to(user):
    qs = EvaluationRun.objects.select_related("submission__student", "execution", "credential")
    if user.role == Role.STUDENT:
        return qs.filter(submission__student__user=user)
    if user.role in (Role.REVIEWER, Role.AGENT_SERVICE):
        return qs
    return qs.none()


class SubmissionListCreateView(generics.ListAPIView):
    permission_classes = [CanSeeSubmissions]
    serializer_class = SubmissionSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        return submissions_visible_to(self.request.user)

    @extend_schema(request=SubmissionCreateSerializer, responses={201: SubmissionSerializer})
    def post(self, request):
        if request.user.role != Role.STUDENT:
            raise PermissionDenied("Only students can submit repositories.")
        serializer = SubmissionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        archive = data.get("archive")
        try:
            submission = create_submission(
                request.user.student_profile,
                title=data["title"],
                repository_url=data.get("repository_url", ""),
                git_ref=data.get("git_ref", ""),
                archive_bytes=archive.read() if archive else None,
            )
        except DjangoValidationError as exc:
            raise ValidationError({"archive": exc.messages}) from exc
        submission = submissions_visible_to(request.user).get(pk=submission.pk)
        return Response(SubmissionSerializer(submission).data, status=status.HTTP_201_CREATED)


class SubmissionDetailView(generics.RetrieveAPIView):
    permission_classes = [CanSeeSubmissions]
    serializer_class = SubmissionSerializer
    lookup_field = "public_id"

    def get_queryset(self):
        return submissions_visible_to(self.request.user)


class SubmissionStatusView(APIView):
    permission_classes = [CanSeeSubmissions]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, public_id):
        submission = get_object_or_404(submissions_visible_to(request.user), public_id=public_id)
        latest = submission.evaluation_runs.order_by("-attempt").first()
        execution = getattr(latest, "execution", None) if latest else None
        return Response(
            {
                "public_id": str(submission.public_id),
                "status": submission.status,
                "latest_run": latest.id if latest else None,
                "run_status": latest.status if latest else None,
                "execution_id": execution.id if execution else None,
                "execution_status": execution.status if execution else None,
                "current_node": execution.current_node if execution else None,
            }
        )


class ReevaluateView(APIView):
    permission_classes = [IsReviewerOrAgent]

    @extend_schema(request=None, responses={202: OpenApiTypes.OBJECT})
    def post(self, request, public_id):
        submission = get_object_or_404(ProjectSubmission, public_id=public_id)
        execution = enqueue_evaluation(submission)
        return Response(
            {"evaluation_run": execution.evaluation_run_id, "execution_id": execution.id},
            status=status.HTTP_202_ACCEPTED,
        )


class EvaluationReportView(APIView):
    permission_classes = [CanSeeSubmissions]

    @extend_schema(responses=EvaluationReportSerializer)
    def get(self, request, run_id):
        qs = runs_visible_to(request.user).prefetch_related(
            "findings",
            "assessments__competency",
            "alignments__job_profile",
            "skill_gaps__job_profile",
            "skill_gaps__competency",
            Prefetch(
                "execution__defense_questions",
                queryset=DefenseQuestion.objects.select_related("competency"),
            ),
        )
        run = get_object_or_404(qs, pk=run_id)
        return Response(EvaluationReportSerializer(run).data)


class MentorFeedbackView(generics.ListCreateAPIView):
    serializer_class = MentorFeedbackSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsReviewer()]
        return [CanSeeSubmissions()]

    def get_run(self) -> EvaluationRun:
        return get_object_or_404(runs_visible_to(self.request.user), pk=self.kwargs["run_id"])

    def get_queryset(self):
        return self.get_run().feedback.select_related("author")

    def perform_create(self, serializer):
        serializer.save(evaluation_run=self.get_run(), author=self.request.user)
