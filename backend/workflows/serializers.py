from rest_framework import serializers

from submissions.serializers import DefenseQuestionSerializer
from workflows.models import AgentExecution, AgentTraceEvent


class TraceEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AgentTraceEvent
        fields = ["seq", "node", "event_type", "payload", "created_at"]


class AgentExecutionSerializer(serializers.ModelSerializer):
    submission = serializers.UUIDField(source="submission.public_id")
    submission_title = serializers.CharField(source="submission.title")
    approved_by = serializers.CharField(source="approved_by.username", default=None)
    events = TraceEventSerializer(many=True)
    defense_questions = DefenseQuestionSerializer(many=True)

    class Meta:
        model = AgentExecution
        fields = [
            "id",
            "thread_id",
            "submission",
            "submission_title",
            "evaluation_run",
            "status",
            "current_node",
            "llm_provider",
            "approval_status",
            "approved_by",
            "approval_comment",
            "decided_at",
            "final_report",
            "error",
            "created_at",
            "updated_at",
            "events",
            "defense_questions",
        ]


class AgentExecutionListSerializer(serializers.ModelSerializer):
    submission = serializers.UUIDField(source="submission.public_id")
    submission_title = serializers.CharField(source="submission.title")
    student_did = serializers.CharField(source="submission.student.did")

    class Meta:
        model = AgentExecution
        fields = [
            "id",
            "submission",
            "submission_title",
            "student_did",
            "evaluation_run",
            "status",
            "current_node",
            "approval_status",
            "created_at",
            "updated_at",
        ]


class ApprovalSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["APPROVE", "REJECT"])
    comment = serializers.CharField(required=False, allow_blank=True, max_length=2000)
