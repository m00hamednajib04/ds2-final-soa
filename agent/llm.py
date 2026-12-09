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


class OralDefenseEvaluation(BaseModel):
    """Structured evaluation of a student's spoken oral-defense response."""

    score_0_100: int = Field(ge=0, le=100)
    verdict: str = Field(pattern=r"^(PASS|PARTIAL|NEEDS_REVIEW)$")
    spoken_feedback: str = Field(min_length=5, max_length=600)
    follow_up_question: str = Field(min_length=5, max_length=300)
    source: str = Field(default="FALLBACK", max_length=24)


def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str = "answer.wav",
    *,
    provider: str | None = None,
    api_key: str | None = None,
    timeout: float = 30.0,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, str]:
    """Transcribe recorded oral-defense audio via Groq Whisper when configured."""
    if not audio_bytes:
        return {"transcript": "", "source": "EMPTY", "error": "Empty audio payload."}

    prov = (provider or os.environ.get("LLM_PROVIDER", "none")).lower()
    key = api_key if api_key is not None else os.environ.get("GROQ_API_KEY", "")
    if prov != "groq" or not key:
        return {
            "transcript": "",
            "source": "UNCONFIGURED",
            "error": (
                "Speech-to-text requires LLM_PROVIDER=groq and GROQ_API_KEY; "
                "enter or edit the transcript directly for offline evaluation."
            ),
        }

    stt_model = os.environ.get("STT_MODEL", "whisper-large-v3")
    try:
        with httpx.Client(timeout=timeout, transport=transport) as client:
            resp = client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {key}"},
                files={"file": (filename or "answer.wav", audio_bytes, "audio/wav")},
                data={"model": stt_model, "response_format": "json"},
            )
            resp.raise_for_status()
            text = str(resp.json().get("text", "")).strip()
    except (httpx.HTTPError, ValueError) as exc:
        return {
            "transcript": "",
            "source": "ERROR",
            "error": f"Audio transcription failed: {exc}",
        }

    if not text:
        return {
            "transcript": "",
            "source": "ERROR",
            "error": "Audio transcription returned empty text.",
        }
    return {"transcript": text, "source": "GROQ_WHISPER", "error": ""}


def _fallback_oral_evaluation(
    question: str,
    answer_text: str,
    evidence_summary: str,
) -> OralDefenseEvaluation:
    """Deterministic evidence-grounded oral answer grader used when no LLM is configured."""
    import re

    stop_words = {
        "and",
        "the",
        "for",
        "are",
        "but",
        "not",
        "you",
        "all",
        "can",
        "use",
        "how",
        "why",
        "who",
        "its",
        "via",
        "our",
        "that",
        "this",
        "with",
        "from",
        "your",
        "have",
        "what",
        "when",
        "where",
        "which",
        "about",
        "would",
        "could",
        "should",
        "their",
        "there",
        "these",
        "those",
        "does",
        "into",
    }
    ref_tokens = {
        tok
        for tok in re.findall(r"[a-z0-9_-]{3,}", f"{question} {evidence_summary}".lower())
        if tok not in stop_words
    }
    answer_words = re.findall(r"[a-z0-9_-]+", answer_text.lower())
    answer_tokens = set(answer_words)
    matched = sorted(ref_tokens & answer_tokens)

    word_count = len(answer_words)
    if word_count < 6:
        return OralDefenseEvaluation(
            score_0_100=25,
            verdict="NEEDS_REVIEW",
            spoken_feedback=(
                "Your answer is too brief to verify understanding. "
                "Explain your architectural choice and reference the specific module or test."
            ),
            follow_up_question=(
                "Which file, security check, or test case proves this behavior in your project?"
            ),
            source="FALLBACK",
        )

    length_pts = min(45, 18 + word_count * 2)
    denom = max(1, min(5, len(ref_tokens)))
    match_pts = min(50, int((len(matched) / denom) * 50))
    score = max(15, min(95, length_pts + match_pts))
    verdict = "PASS" if score >= 70 else ("PARTIAL" if score >= 45 else "NEEDS_REVIEW")

    if matched:
        cited = ", ".join(matched[:3])
        feedback = (
            f"Good explanation touching on {cited}. "
            "To make it stronger for the jury, cite exact error handling and test coverage."
        )
    else:
        feedback = (
            "You explained the general idea, but did not reference concrete project evidence. "
            "Mention exact file paths, competency evidence, or test results from your report."
        )

    follow_up = (
        "How would your implementation behave on invalid input or a failing dependency, "
        "and which test verifies that?"
    )
    return OralDefenseEvaluation(
        score_0_100=score,
        verdict=verdict,
        spoken_feedback=feedback,
        follow_up_question=follow_up,
        source="FALLBACK",
    )


def evaluate_oral_answer(
    question: str,
    answer_text: str,
    evidence_summary: str,
    *,
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    timeout: float = 20.0,
    transport: httpx.BaseTransport | None = None,
) -> OralDefenseEvaluation:
    """Evaluate a student's spoken answer against measured project evidence."""
    import json

    answer_clean = (answer_text or "").strip()
    prov = (provider or os.environ.get("LLM_PROVIDER", "none")).lower()
    key = api_key if api_key is not None else os.environ.get("GROQ_API_KEY", "")

    if prov == "none" or (prov == "groq" and not key):
        return _fallback_oral_evaluation(question, answer_clean, evidence_summary)

    system_prompt = (
        "You are an oral-defense examiner for a software engineering project. "
        "Evaluate the student's spoken answer strictly against the provided evidence. "
        "Return ONLY valid JSON with keys: score_0_100 (int 0-100), verdict "
        "(PASS, PARTIAL, or NEEDS_REVIEW), spoken_feedback (concise plain text under 55 words "
        "suitable for text-to-speech with no markdown), and follow_up_question (ending with ?)."
    )
    user_prompt = (
        f"Question: {question}\n\n"
        f"Measured Project Evidence:\n{evidence_summary}\n\n"
        f"Student Spoken Answer:\n{answer_clean}"
    )

    try:
        with httpx.Client(timeout=timeout, transport=transport) as client:
            if prov == "groq":
                chosen_model = model or os.environ.get("LLM_MODEL") or "llama-3.3-70b-versatile"
                resp = client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}"},
                    json={
                        "model": chosen_model,
                        "temperature": 0.2,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                raw = resp.json()["choices"][0]["message"]["content"]
                source_tag = "GROQ_LLM"
            elif prov == "ollama":
                chosen_model = model or os.environ.get("LLM_MODEL") or "llama3.1"
                ollama_root = (
                    base_url or os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
                ).rstrip("/")
                resp = client.post(
                    f"{ollama_root}/api/chat",
                    json={
                        "model": chosen_model,
                        "stream": False,
                        "format": "json",
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                raw = resp.json()["message"]["content"]
                source_tag = "OLLAMA_LLM"
            else:
                return _fallback_oral_evaluation(question, answer_clean, evidence_summary)

        parsed = json.loads(raw)
        follow_up = str(parsed.get("follow_up_question", "")).strip()
        if follow_up and not follow_up.endswith("?"):
            follow_up = f"{follow_up}?"
        return OralDefenseEvaluation(
            score_0_100=int(parsed["score_0_100"]),
            verdict=str(parsed["verdict"]).strip().upper(),
            spoken_feedback=str(parsed["spoken_feedback"]).strip(),
            follow_up_question=follow_up,
            source=source_tag,
        )
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return _fallback_oral_evaluation(question, answer_clean, evidence_summary)
