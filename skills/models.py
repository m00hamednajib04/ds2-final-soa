"""Pydantic models shared by the skills, the MCP server and the agent."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from skills.base import StrictModel

Severity = Literal["INFO", "LOW", "MEDIUM", "HIGH"]


class Finding(StrictModel):
    rule_id: str
    category: str
    severity: Severity
    file_path: str
    line: int
    description: str
    evidence: str = ""
    remediation: str = ""


class SignalContribution(StrictModel):
    signal: str
    metric: str
    value: float
    mode: str
    normalised: float
    weight: float
    contribution: float


class CompetencyScore(StrictModel):
    code: str
    name: str
    score: float = Field(ge=0, le=100)
    level: int = Field(ge=0, le=5)
    evidence_factor: float = 1.0
    signals: list[SignalContribution] = []


class TestSummary(StrictModel):
    status: str
    collected: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0
    duration_seconds: float = 0.0
    output_tail: str = ""


class Alignment(StrictModel):
    job_profile: str
    title: str
    market: Literal["TN", "EU"]
    alignment_score: float
    covered_requirements: int
    total_requirements: int


class Gap(StrictModel):
    job_profile: str
    market: Literal["TN", "EU"]
    competency: str
    required_level: int
    demonstrated_level: int
    demonstrated_score: float
    severity: Literal["MINOR", "MAJOR", "CRITICAL"]
    priority: float
    explanation: str
    recommendations: list[str]
