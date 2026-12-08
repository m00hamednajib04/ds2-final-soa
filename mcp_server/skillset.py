"""Wiring of the three skills from environment configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass

from blockchain.client import RegistryClient
from evaluator.client import EvaluatorClient
from skills.ast_architecture_auditor import PythonASTArchitectureAuditorSkill
from skills.credential_minter import W3CVerifiableCredentialMinterSkill
from skills.job_market_analyzer import JobMarketSkillGapAnalyzerSkill


@dataclass
class SkillSet:
    auditor: PythonASTArchitectureAuditorSkill
    analyzer: JobMarketSkillGapAnalyzerSkill
    minter: W3CVerifiableCredentialMinterSkill

    @classmethod
    def from_env(cls) -> SkillSet:
        evaluator = EvaluatorClient(
            os.environ.get("EVALUATOR_GRPC_TARGET", "localhost:50051"),
            timeout_seconds=float(os.environ.get("EVALUATOR_TIMEOUT_SECONDS", "180")),
        )
        return cls(
            auditor=PythonASTArchitectureAuditorSkill(evaluator),
            analyzer=JobMarketSkillGapAnalyzerSkill(),
            minter=W3CVerifiableCredentialMinterSkill(
                lambda signer: RegistryClient.from_env(with_signer=signer),
                os.environ["ISSUER_PRIVATE_KEY"],
            ),
        )
