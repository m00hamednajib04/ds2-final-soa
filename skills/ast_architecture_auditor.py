"""PythonASTArchitectureAuditorSkill — audits a repository through the isolated gRPC evaluator."""

from __future__ import annotations

import base64
import binascii

from pydantic import Field

from evaluator.client import EvaluatorClient, EvaluatorError
from skills.base import Skill, SkillError, StrictModel
from skills.competency_engine import score_competencies
from skills.models import CompetencyScore, Finding, TestSummary

MAX_ARCHIVE_B64 = 14 * 1024 * 1024  # ≈ 10 MiB binary


class AuditInput(StrictModel):
    submission_ref: str = Field(min_length=1, max_length=80)
    archive_b64: str = Field(min_length=4, max_length=MAX_ARCHIVE_B64)
    run_tests: bool = True


class AuditOutput(StrictModel):
    job_id: str
    analyzer_version: str
    archive_sha256: str
    report_digest: str
    metrics: dict[str, float]
    derived_metrics: dict[str, float]
    frameworks: dict[str, list[str]]
    findings: list[Finding]
    tests: TestSummary
    taxonomy_version: str
    competencies: list[CompetencyScore]
    severity_counts: dict[str, int]
    grpc_trace: list[dict]


class PythonASTArchitectureAuditorSkill(Skill[AuditInput, AuditOutput]):
    name = "PythonASTArchitectureAuditorSkill"
    description = (
        "Sends the repository archive to the isolated evaluator over gRPC (AST architecture, "
        "complexity, security patterns, sandboxed tests) and converts the evidence into "
        "explainable competency scores."
    )
    input_model = AuditInput
    output_model = AuditOutput

    def __init__(self, evaluator: EvaluatorClient):
        self.evaluator = evaluator

    def execute(self, data: AuditInput) -> dict:
        try:
            archive = base64.b64decode(data.archive_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise SkillError("archive_b64 is not valid base64") from exc
        try:
            result = self.evaluator.evaluate(archive, data.submission_ref, data.run_tests)
        except EvaluatorError as exc:
            raise SkillError(f"evaluator failed: {exc}") from exc
        report = result["report"]
        scored = score_competencies(report)
        counts = dict.fromkeys(("HIGH", "MEDIUM", "LOW", "INFO"), 0)
        for finding in report["findings"]:
            counts[finding["severity"]] += 1
        return {
            "job_id": result["job_id"],
            "analyzer_version": report["analyzer_version"],
            "archive_sha256": report["archive_sha256"],
            "report_digest": report["report_digest"],
            "metrics": report["metrics"],
            "derived_metrics": scored["derived_metrics"],
            "frameworks": report["imports"]["frameworks"],
            "findings": report["findings"],
            "tests": report["tests"],
            "taxonomy_version": scored["taxonomy_version"],
            "competencies": scored["competencies"],
            "severity_counts": counts,
            "grpc_trace": result["grpc_trace"],
        }
