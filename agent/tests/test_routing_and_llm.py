import json

import httpx
import pytest

from agent import routing
from agent.llm import (
    FallbackQuestionGenerator,
    LLMError,
    LLMQuestionGenerator,
    evidence_context,
    question_generator_from_env,
    review_questions,
)

STATE = {
    "findings": [
        {
            "file_path": "app.py",
            "line": 3,
            "rule_id": "TSK-S101",
            "severity": "HIGH",
            "category": "SECURITY",
            "description": "Use of eval()",
        },
    ],
    "competency_scores": [
        {"code": "PY_CORE", "name": "Python programming", "level": 3, "score": 60.0},
        {"code": "TESTING", "name": "Software testing", "level": 1, "score": 20.0},
        {"code": "SECURITY", "name": "Secure coding", "level": 0, "score": 5.0},
    ],
    "skill_gaps": [
        {
            "job_profile": "TN-JR-PY-BACKEND",
            "competency": "TESTING",
            "required_level": 2,
            "demonstrated_level": 1,
        },
    ],
    "evaluation": {"tests": {"status": "PASSED"}, "frameworks": {}},
}


def test_routing_decisions():
    assert routing.after_evaluation({"error": ""}) == "extract_competencies"
    assert (
        routing.after_evaluation({"error": "x", "evaluation_attempts": 1}) == "evaluate_repository"
    )
    assert routing.after_evaluation({"error": "x", "evaluation_attempts": 2}) == "final_report"
    assert routing.after_review({"question_feedback": ["bad"]}) == "generate_defense_questions"
    assert routing.after_review({"question_feedback": []}) == "check_eligibility"
    assert routing.after_eligibility({"eligibility": {"eligible": True}}) == "human_approval"
    assert routing.after_eligibility({"eligibility": {"eligible": False}}) == "final_report"
    assert routing.after_approval({"approval_status": "APPROVED"}) == "issue_credential"
    assert routing.after_approval({"approval_status": "REJECTED"}) == "final_report"


def test_fallback_questions_pass_review_and_cite_evidence():
    questions = FallbackQuestionGenerator().generate(evidence_context(STATE), [])
    assert review_questions(questions, STATE) == []
    assert all(q["source"] == "FALLBACK" for q in questions)
    assert questions[0]["evidence_ref"] == "app.py:3"


def test_review_detects_problems():
    issues = review_questions(
        [{"question": "no question mark", "evidence_ref": "nowhere", "competency": "XYZ"}], STATE
    )
    assert any("between 3 and 7" in i for i in issues)
    assert any("unknown evidence" in i for i in issues)
    assert any("unknown competency" in i for i in issues)


def _llm_json(questions):
    return json.dumps({"questions": questions})


GOOD = [
    {
        "question": "Why did you call eval() at app.py line 3 and what would you use instead?",
        "competency": "SECURITY",
        "rationale": "risk",
        "evidence_ref": "app.py:3",
    },
]


def test_groq_provider_parses_structured_output():
    # httpx.MockTransport stands in for the remote Groq API (no credentials in CI).
    def handler(request: httpx.Request):
        assert request.url.host == "api.groq.com"
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["response_format"] == {"type": "json_object"}
        return httpx.Response(200, json={"choices": [{"message": {"content": _llm_json(GOOD)}}]})

    gen = LLMQuestionGenerator(
        "groq", "m", api_key="test-key", transport=httpx.MockTransport(handler)
    )
    out = gen.generate(evidence_context(STATE), [])
    assert out[0]["source"] == "LLM" and out[0]["evidence_ref"] == "app.py:3"


def test_ollama_provider_and_feedback_forwarding():
    seen = {}

    def handler(request: httpx.Request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"message": {"content": _llm_json(GOOD)}})

    gen = LLMQuestionGenerator(
        "ollama", "llama3.1", base_url="http://ollama:11434", transport=httpx.MockTransport(handler)
    )
    gen.generate(evidence_context(STATE), ["question 1 must end with '?'"])
    assert seen["body"]["format"] == "json"
    assert "must end with" in seen["body"]["messages"][-1]["content"]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, json={"error": "boom"}),
        httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]}),
        httpx.Response(200, json={"choices": [{"message": {"content": '{"questions": []}'}}]}),
    ],
    ids=["http-error", "invalid-json", "schema-violation"],
)
def test_llm_failures_raise_llm_error(response):
    gen = LLMQuestionGenerator(
        "groq", "m", api_key="k", transport=httpx.MockTransport(lambda r: response)
    )
    with pytest.raises(LLMError):
        gen.generate(evidence_context(STATE), [])


def test_llm_timeout_raises_llm_error():
    def handler(request):
        raise httpx.ReadTimeout("timed out", request=request)

    gen = LLMQuestionGenerator("groq", "m", api_key="k", transport=httpx.MockTransport(handler))
    with pytest.raises(LLMError):
        gen.generate(evidence_context(STATE), [])


def test_provider_selection_from_env(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    assert question_generator_from_env().provider == "fallback"
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert question_generator_from_env().provider == "fallback"  # no key → fallback
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    assert question_generator_from_env().provider == "ollama"
