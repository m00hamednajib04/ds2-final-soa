"""Oral-defense question generation: Groq / Ollama LLM with a deterministic fallback.

LLM output is always validated (pydantic) and tagged ``source=LLM``; any timeout, HTTP error
or invalid JSON falls back to deterministic templates tagged ``source=FALLBACK``. Generated
questions are never mixed with measured evidence: they only *reference* evidence ids.
"""

from __future__ import annotations

import json
import os
from typing import Protocol

import httpx
from pydantic import BaseModel, Field, ValidationError


class DefenseQuestion(BaseModel):
    question: str = Field(min_length=20, max_length=400)
    competency: str | None = None
    rationale: str = Field(default="", max_length=400)
    evidence_ref: str = Field(default="", max_length=200)


class DefenseQuestionSet(BaseModel):
    questions: list[DefenseQuestion] = Field(min_length=1, max_length=10)


class LLMError(RuntimeError):
    pass


class QuestionGenerator(Protocol):
    provider: str

    def generate(self, context: dict, feedback: list[str]) -> list[dict]: ...


def evidence_context(state: dict) -> dict:
    """Compact, PII-free evidence summary given to the question generator."""
    findings = [
        {
            "ref": f"{f['file_path']}:{f['line']}",
            "rule": f["rule_id"],
            "severity": f["severity"],
            "description": f["description"],
        }
        for f in state.get("findings", [])
        if f["severity"] in ("HIGH", "MEDIUM")
    ][:8]
    comps = sorted(state.get("competency_scores", []), key=lambda c: -c["score"])
    gaps = state.get("skill_gaps", [])[:5]
    return {
        "findings": findings,
        "strongest": [
            {"code": c["code"], "name": c["name"], "level": c["level"]} for c in comps[:3]
        ],
        "weakest": [
            {"code": c["code"], "name": c["name"], "level": c["level"]} for c in comps[-3:]
        ],
        "gaps": [
            {
                "ref": f"{g['job_profile']}/{g['competency']}",
                "competency": g["competency"],
                "required": g["required_level"],
                "demonstrated": g["demonstrated_level"],
            }
            for g in gaps
        ],
        "tests": state.get("evaluation", {}).get("tests", {}).get("status", "UNKNOWN"),
        "frameworks": state.get("evaluation", {}).get("frameworks", {}),
    }


class FallbackQuestionGenerator:
    provider = "fallback"

    def generate(self, context: dict, feedback: list[str]) -> list[dict]:
        questions: list[dict] = []
        for f in context["findings"][:2]:
            questions.append(
                {
                    "question": f"At {f['ref']} the audit reported '{f['description']}'. Explain "
                    "why this is risky and how you would change the code?",
                    "competency": "SECURITY" if f["rule"].startswith("TSK-S") else "SW_ARCH",
                    "rationale": f"{f['severity']} finding {f['rule']}",
                    "evidence_ref": f["ref"],
                }
            )
        for s in context["strongest"][:2]:
            questions.append(
                {
                    "question": f"Your strongest measured area is {s['name']} "
                    f"(level {s['level']}). Which design decision in your repository best "
                    "demonstrates it, and why?",
                    "competency": s["code"],
                    "rationale": "Confirm that measured evidence reflects the student's own work",
                    "evidence_ref": s["code"],
                }
            )
        for g in context["gaps"][:2]:
            questions.append(
                {
                    "question": f"The {g['ref'].split('/')[0]} profile expects "
                    f"{g['competency']} at level {g['required']}, your evidence shows level "
                    f"{g['demonstrated']}. What would you add to the project to close this gap?",
                    "competency": g["competency"],
                    "rationale": "Job-market skill gap",
                    "evidence_ref": g["ref"],
                }
            )
        questions.append(
            {
                "question": f"Your test suite status is {context['tests']}. Which behaviour is "
                "least covered by tests, and how would you test it?",
                "competency": "TESTING",
                "rationale": "Testing practice",
                "evidence_ref": "TESTING",
            }
        )
        return [{**q, "source": "FALLBACK"} for q in questions[:7]]


SYSTEM_PROMPT = (
    "You are an examiner preparing a Socratic oral defense for a university software project. "
    'Use ONLY the evidence provided. Return JSON: {"questions": [{"question": str, '
    '"competency": str, "rationale": str, "evidence_ref": str}]}. Write 4 to 6 open '
    "questions ending with '?'. evidence_ref must be copied from a 'ref' or competency 'code' "
    "in the evidence."
)


class LLMQuestionGenerator:
    def __init__(
        self,
        provider: str,
        model: str,
        *,
        api_key: str = "",
        base_url: str = "",
        timeout: float = 20,
        transport: httpx.BaseTransport | None = None,
    ):
        if provider not in {"groq", "ollama"}:
            raise ValueError(f"unsupported LLM provider {provider}")
        self.provider = provider
        self.model = model
        self.api_key = api_key
        self.base_url = base_url
        self.timeout = timeout
        self.transport = transport

    def _request(self, messages: list[dict]) -> str:
        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            if self.provider == "groq":
                resp = client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={
                        "model": self.model,
                        "messages": messages,
                        "response_format": {"type": "json_object"},
                        "temperature": 0.2,
                    },
                )
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"]
            resp = client.post(
                f"{self.base_url.rstrip('/')}/api/chat",
                json={"model": self.model, "messages": messages, "format": "json", "stream": False},
            )
            resp.raise_for_status()
            return resp.json()["message"]["content"]

    def generate(self, context: dict, feedback: list[str]) -> list[dict]:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "Evidence:\n" + json.dumps(context, sort_keys=True)},
        ]
        if feedback:
            messages.append(
                {"role": "user", "content": "Fix these problems:\n- " + "\n- ".join(feedback)}
            )
        try:
            raw = self._request(messages)
            parsed = DefenseQuestionSet.model_validate(json.loads(raw))
        except (httpx.HTTPError, KeyError, json.JSONDecodeError, ValidationError) as exc:
            raise LLMError(f"{self.provider} generation failed: {type(exc).__name__}") from exc
        return [{**q.model_dump(), "source": "LLM"} for q in parsed.questions]


def question_generator_from_env() -> QuestionGenerator:
    provider = os.environ.get("LLM_PROVIDER", "none").lower()
    timeout = float(os.environ.get("LLM_TIMEOUT_SECONDS", "20"))
    if provider == "groq" and os.environ.get("GROQ_API_KEY"):
        return LLMQuestionGenerator(
            "groq",
            os.environ.get("LLM_MODEL") or "llama-3.3-70b-versatile",
            api_key=os.environ["GROQ_API_KEY"],
            timeout=timeout,
        )
    if provider == "ollama":
        return LLMQuestionGenerator(
            "ollama",
            os.environ.get("LLM_MODEL") or "llama3.1",
            base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434"),
            timeout=timeout,
        )
    return FallbackQuestionGenerator()


def review_questions(questions: list[dict], state: dict) -> list[str]:
    """Deterministic quality gate for generated questions (drives the correction loop)."""
    issues: list[str] = []
    if not 3 <= len(questions) <= 7:
        issues.append(f"provide between 3 and 7 questions (got {len(questions)})")
    valid_refs = {f"{f['file_path']}:{f['line']}" for f in state.get("findings", [])}
    valid_refs |= {c["code"] for c in state.get("competency_scores", [])}
    valid_refs |= {f"{g['job_profile']}/{g['competency']}" for g in state.get("skill_gaps", [])}
    codes = {c["code"] for c in state.get("competency_scores", [])}
    seen: set[str] = set()
    for i, q in enumerate(questions, 1):
        text = q.get("question", "").strip()
        if not text.endswith("?"):
            issues.append(f"question {i} must end with '?'")
        if text.lower() in seen:
            issues.append(f"question {i} duplicates another question")
        seen.add(text.lower())
        if q.get("evidence_ref") not in valid_refs:
            issues.append(f"question {i} cites unknown evidence '{q.get('evidence_ref')}'")
        if q.get("competency") and q["competency"] not in codes:
            issues.append(f"question {i} uses unknown competency '{q['competency']}'")
    return issues
