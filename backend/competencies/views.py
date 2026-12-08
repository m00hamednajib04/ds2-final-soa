from collections import defaultdict

from django.db.models import Prefetch
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import roles
from competencies.models import (
    Competency,
    CompetencyAssessment,
    JobAlignment,
    JobMarketProfile,
    JobRequirement,
)
from competencies.serializers import CompetencySerializer, JobProfileSerializer
from credentials.models import CredentialStatus, VerifiableCredential
from submissions.models import MentorFeedback


class CompetencyListView(generics.ListAPIView):
    serializer_class = CompetencySerializer
    queryset = Competency.objects.all()
    pagination_class = None


class JobProfileListView(generics.ListAPIView):
    serializer_class = JobProfileSerializer
    pagination_class = None

    def get_queryset(self):
        qs = JobMarketProfile.objects.prefetch_related(
            Prefetch("requirements", queryset=JobRequirement.objects.select_related("competency"))
        )
        market = self.request.query_params.get("market")
        return qs.filter(market=market) if market else qs


class TalentSearchView(APIView):
    """Employer view of credentialed (pseudonymous) students and their measured competencies."""

    permission_classes = [roles(Role.EMPLOYER, Role.REVIEWER)]

    @extend_schema(
        parameters=[
            OpenApiParameter("competency", str),
            OpenApiParameter("min_level", int),
            OpenApiParameter("job_profile", str),
        ],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request):
        competency = request.query_params.get("competency")
        job_profile = request.query_params.get("job_profile")
        try:
            min_level = int(request.query_params.get("min_level", 0))
        except ValueError as exc:
            raise ValidationError({"min_level": "must be an integer"}) from exc

        credentials = list(
            VerifiableCredential.objects.filter(status=CredentialStatus.ISSUED)
            .select_related("student")
            .order_by("-issued_at")
        )
        run_ids = [c.evaluation_run_id for c in credentials]
        levels: dict[int, dict] = defaultdict(dict)
        for a in CompetencyAssessment.objects.filter(evaluation_run_id__in=run_ids).select_related(
            "competency"
        ):
            levels[a.evaluation_run_id][a.competency.code] = {
                "score": float(a.score),
                "level": a.level,
            }
        alignment: dict[int, dict] = defaultdict(dict)
        for al in JobAlignment.objects.filter(evaluation_run_id__in=run_ids).select_related(
            "job_profile"
        ):
            alignment[al.evaluation_run_id][al.job_profile.code] = float(al.alignment_score)

        feedback: dict[int, list] = defaultdict(list)
        for fb in MentorFeedback.objects.filter(evaluation_run_id__in=run_ids).order_by(
            "created_at"
        ):
            feedback[fb.evaluation_run_id].append({"rating": fb.rating, "comment": fb.comment})

        results = []
        for cred in credentials:
            comp = levels[cred.evaluation_run_id]
            if competency and comp.get(competency, {}).get("level", 0) < min_level:
                continue
            results.append(
                {
                    "subject_did": cred.subject_did,
                    "university": cred.student.university,
                    "program": cred.student.program,
                    "credential_id": cred.credential_id,
                    "issued_at": cred.issued_at,
                    "competencies": comp,
                    "job_alignment": alignment[cred.evaluation_run_id],
                    "mentor_feedback": feedback[cred.evaluation_run_id],
                }
            )
        if job_profile:
            results.sort(key=lambda r: r["job_alignment"].get(job_profile, 0), reverse=True)
        return Response({"count": len(results), "results": results})
