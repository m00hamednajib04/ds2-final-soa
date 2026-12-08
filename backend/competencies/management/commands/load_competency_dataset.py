"""Load (idempotently) the versioned taxonomy and job profiles from data/*.json."""

from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from competencies.models import Competency, JobMarketProfile, JobRequirement
from skills.datasets import load_job_profiles, load_taxonomy


class Command(BaseCommand):
    help = "Load data/competencies.json and data/job_profiles.json into the database."

    @transaction.atomic
    def handle(self, *args, **options):
        taxonomy = load_taxonomy()
        for comp in taxonomy.competencies:
            Competency.objects.update_or_create(
                code=comp.code,
                defaults={
                    "name": comp.name,
                    "area": comp.area,
                    "description": comp.description,
                    "taxonomy_version": taxonomy.version,
                },
            )
        profiles = load_job_profiles()
        by_code = {c.code: c for c in Competency.objects.all()}
        for spec in profiles.profiles:
            profile, _ = JobMarketProfile.objects.update_or_create(
                code=spec.code,
                defaults={
                    "title": spec.title,
                    "market": spec.market,
                    "category": spec.category,
                    "isco_group": spec.isco_group,
                    "source_note": spec.source_note,
                    "dataset_version": profiles.version,
                },
            )
            profile.requirements.exclude(
                competency__code__in=[r.competency for r in spec.requirements]
            ).delete()
            for req in spec.requirements:
                JobRequirement.objects.update_or_create(
                    profile=profile,
                    competency=by_code[req.competency],
                    defaults={
                        "required_level": req.required_level,
                        "weight": Decimal(str(req.weight)),
                    },
                )
        self.stdout.write(
            f"taxonomy {taxonomy.version}: {len(taxonomy.competencies)} competencies; "
            f"job profiles {profiles.version}: {len(profiles.profiles)} profiles"
        )
