from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import IsReviewer, IsReviewerOrAgent, roles
from workflows.models import AgentExecution, DefenseQuestion
from workflows.serializers import (
    AgentExecutionListSerializer,
    AgentExecutionSerializer,
    ApprovalSerializer,
)
from workflows.services import record_approval

CanSeeExecutions = roles(Role.STUDENT, Role.REVIEWER, Role.AGENT_SERVICE)


def executions_visible_to(user):
    qs = AgentExecution.objects.select_related("submission__student", "approved_by")
    if user.role == Role.STUDENT:
        return qs.filter(submission__student__user=user)
    if user.role in (Role.REVIEWER, Role.AGENT_SERVICE):
        return qs
    return qs.none()


class ExecutionListView(generics.ListAPIView):
    permission_classes = [IsReviewerOrAgent]
    serializer_class = AgentExecutionListSerializer

    def get_queryset(self):
        qs = executions_visible_to(self.request.user)
        status_filter = self.request.query_params.get("status")
        return qs.filter(status=status_filter) if status_filter else qs


class ExecutionDetailView(generics.RetrieveAPIView):
    permission_classes = [CanSeeExecutions]
    serializer_class = AgentExecutionSerializer

    def get_queryset(self):
        return executions_visible_to(self.request.user).prefetch_related(
            "events",
            Prefetch(
                "defense_questions", queryset=DefenseQuestion.objects.select_related("competency")
            ),
        )


class ApprovalView(APIView):
    permission_classes = [IsReviewer]

    @extend_schema(request=ApprovalSerializer, responses=AgentExecutionListSerializer)
    def post(self, request, pk):
        get_object_or_404(AgentExecution, pk=pk)
        serializer = ApprovalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        execution = record_approval(
            pk,
            request.user,
            serializer.validated_data["decision"],
            serializer.validated_data.get("comment", ""),
        )
        return Response(AgentExecutionListSerializer(execution).data)
