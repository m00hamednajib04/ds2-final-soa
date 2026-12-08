"""Typed loaders for the versioned competency taxonomy and job-profile datasets."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class Signal(BaseModel):
    id: str
    metric: str
    weight: float = Field(gt=0, le=1)
    mode: Literal["cap", "ratio", "inverse", "boolean"]
    cap: float | None = None
    good: float | None = None
    bad: float | None = None

    @model_validator(mode="after")
    def _check_params(self) -> Signal:
        if self.mode == "cap" and not self.cap:
            raise ValueError(f"signal {self.id}: cap mode needs cap")
        if self.mode == "inverse" and (
            self.good is None or self.bad is None or self.bad <= self.good
        ):
            raise ValueError(f"signal {self.id}: inverse mode needs good < bad")
        return self


class CompetencyDef(BaseModel):
    code: str
    name: str
    area: str
    description: str
    signals: list[Signal]
    gating_metric: str | None = None
    improvement_actions: list[str]

    @model_validator(mode="after")
    def _weights_sum_to_one(self) -> CompetencyDef:
        total = sum(s.weight for s in self.signals)
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"{self.code}: signal weights sum to {total}, expected 1")
        return self


class LevelBand(BaseModel):
    level: int = Field(ge=0, le=5)
    min_score: float = Field(ge=0, le=100)


class Taxonomy(BaseModel):
    version: str
    name: str
    notice: str
    level_bands: list[LevelBand]
    competencies: list[CompetencyDef]

    def get(self, code: str) -> CompetencyDef:
        for comp in self.competencies:
            if comp.code == code:
                return comp
        raise KeyError(code)


class Requirement(BaseModel):
    competency: str
    required_level: int = Field(ge=1, le=5)
    weight: float = Field(gt=0, le=1)


class JobProfileDef(BaseModel):
    code: str
    title: str
    market: Literal["TN", "EU"]
    category: str
    isco_group: str
    source_note: str
    requirements: list[Requirement]


class JobProfiles(BaseModel):
    version: str
    taxonomy_version: str
    notice: str
    profiles: list[JobProfileDef]


@lru_cache
def load_taxonomy(path: Path = DATA_DIR / "competencies.json") -> Taxonomy:
    return Taxonomy.model_validate(json.loads(path.read_text(encoding="utf-8")))


@lru_cache
def load_job_profiles(path: Path = DATA_DIR / "job_profiles.json") -> JobProfiles:
    profiles = JobProfiles.model_validate(json.loads(path.read_text(encoding="utf-8")))
    codes = {c.code for c in load_taxonomy().competencies}
    for profile in profiles.profiles:
        unknown = {r.competency for r in profile.requirements} - codes
        if unknown:
            raise ValueError(f"{profile.code} references unknown competencies {unknown}")
    return profiles
