from rest_framework import serializers

from competencies.models import Competency, JobMarketProfile, JobRequirement


class CompetencySerializer(serializers.ModelSerializer):
    class Meta:
        model = Competency
        fields = ["code", "name", "area", "description", "taxonomy_version"]


class RequirementSerializer(serializers.ModelSerializer):
    competency = serializers.CharField(source="competency.code")

    class Meta:
        model = JobRequirement
        fields = ["competency", "required_level", "weight"]


class JobProfileSerializer(serializers.ModelSerializer):
    requirements = RequirementSerializer(many=True)

    class Meta:
        model = JobMarketProfile
        fields = [
            "code",
            "title",
            "market",
            "category",
            "isco_group",
            "source_note",
            "dataset_version",
            "requirements",
        ]
