from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.views import MeView, RegisterView
from api.system import SystemStatusView
from competencies.views import CompetencyListView, JobProfileListView, TalentSearchView
from credentials.views import (
    CredentialDetailView,
    CredentialListView,
    CredentialRevokeView,
    CredentialVerifyView,
    DidResolveView,
)
from submissions.views import (
    EvaluationReportView,
    MentorFeedbackView,
    OralDefenseRespondView,
    ReevaluateView,
    SubmissionDetailView,
    SubmissionListCreateView,
    SubmissionStatusView,
)
from workflows.stream import execution_events
from workflows.views import ApprovalView, ExecutionDetailView, ExecutionListView

urlpatterns = [
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/token/", TokenObtainPairView.as_view(), name="auth-token"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="auth-token-refresh"),
    path("auth/me/", MeView.as_view(), name="auth-me"),
    path("submissions/", SubmissionListCreateView.as_view(), name="submission-list"),
    path("submissions/<uuid:public_id>/", SubmissionDetailView.as_view(), name="submission-detail"),
    path(
        "submissions/<uuid:public_id>/status/",
        SubmissionStatusView.as_view(),
        name="submission-status",
    ),
    path(
        "submissions/<uuid:public_id>/reevaluate/",
        ReevaluateView.as_view(),
        name="submission-reevaluate",
    ),
    path("evaluations/<int:run_id>/report/", EvaluationReportView.as_view(), name="report"),
    path("evaluations/<int:run_id>/feedback/", MentorFeedbackView.as_view(), name="feedback"),
    path(
        "evaluations/<int:run_id>/oral-defense/",
        OralDefenseRespondView.as_view(),
        name="oral-defense",
    ),
    path("executions/", ExecutionListView.as_view(), name="execution-list"),
    path("executions/<int:pk>/", ExecutionDetailView.as_view(), name="execution-detail"),
    path("executions/<int:pk>/approval/", ApprovalView.as_view(), name="execution-approval"),
    path("executions/<int:pk>/events/", execution_events, name="execution-events"),
    path("credentials/verify/", CredentialVerifyView.as_view(), name="credential-verify"),
    path("did/<str:did>/", DidResolveView.as_view(), name="did-resolve"),
    path("system/status/", SystemStatusView.as_view(), name="system-status"),
    path("credentials/", CredentialListView.as_view(), name="credential-list"),
    path(
        "credentials/<path:credential_id>/revoke/",
        CredentialRevokeView.as_view(),
        name="credential-revoke",
    ),
    path(
        "credentials/<path:credential_id>/",
        CredentialDetailView.as_view(),
        name="credential-detail",
    ),
    path("competencies/", CompetencyListView.as_view(), name="competency-list"),
    path("job-profiles/", JobProfileListView.as_view(), name="job-profile-list"),
    path("talent/", TalentSearchView.as_view(), name="talent-search"),
]
