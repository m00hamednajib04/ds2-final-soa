"""JobMarketSkillGapAnalyzerSkill — compares demonstrated competencies with job profiles."""

from __future__ import annotations

from collections import defaultdict
from typing import Literal

from pydantic import Field

from skills.base import Skill, SkillError, StrictModel
from skills.datasets import load_job_profiles, load_taxonomy
from skills.job_market import align_profiles
from skills.models import Alignment, CompetencyScore, Gap


class GapInput(StrictModel):
    competencies: list[CompetencyScore] = Field(min_length=1)
    markets: list[Literal["TN", "EU"]] | None = None
    profile_codes: list[str] | None = None


class LearningStep(StrictModel):
    competency: str
    name: str
    target_level: int
    current_level: int
    total_priority: float
    affected_profiles: list[str]
    actions: list[str]


class GapOutput(StrictModel):
    dataset_version: str
    dataset_notice: str
    alignments: list[Alignment]
    gaps: list[Gap]
    learning_plan: list[LearningStep]


class JobMarketSkillGapAnalyzerSkill(Skill[GapInput, GapOutput]):
    name = "JobMarketSkillGapAnalyzerSkill"
    description = (
        "Aligns measured competency levels with the versioned Tunisian/EU job-profile dataset, "
        "explains each gap and derives a prioritised learning plan."
    )
    input_model = GapInput
    output_model = GapOutput

    def execute(self, data: GapInput) -> dict:
        known = {p.code for p in load_job_profiles().profiles}
        unknown = set(data.profile_codes or []) - known
        if unknown:
            raise SkillError(f"unknown job profiles: {sorted(unknown)}")
        result = align_profiles(
            [c.model_dump() for c in data.competencies],
            markets=data.markets,
            profile_codes=data.profile_codes,
        )
        taxonomy = load_taxonomy()
        grouped: dict[str, list[dict]] = defaultdict(list)
        for gap in result["gaps"]:
            grouped[gap["competency"]].append(gap)
        plan = []
        for code, gaps in grouped.items():
            comp = taxonomy.get(code)
            plan.append(
                {
                    "competency": code,
                    "name": comp.name,
                    "target_level": max(g["required_level"] for g in gaps),
                    "current_level": gaps[0]["demonstrated_level"],
                    "total_priority": round(sum(g["priority"] for g in gaps), 3),
                    "affected_profiles": sorted({g["job_profile"] for g in gaps}),
                    "actions": comp.improvement_actions,
                }
            )
        plan.sort(key=lambda s: (-s["total_priority"], s["competency"]))
        return {**result, "learning_plan": plan}
