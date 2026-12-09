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


def test_transcribe_audio_bytes_groq_and_unconfigured(monkeypatch):
    import httpx

    from agent.llm import transcribe_audio_bytes

    monkeypatch.setenv("LLM_PROVIDER", "none")
    offline = transcribe_audio_bytes(b"RIFF....", "ans.wav")
    assert offline["source"] == "UNCONFIGURED"
    assert offline["transcript"] == ""

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.groq.com/openai/v1/audio/transcriptions"
        return httpx.Response(200, json={"text": "We validated input with Django validators."})

    ok = transcribe_audio_bytes(
        b"RIFF....",
        "ans.wav",
        provider="groq",
        api_key="test-key",
        transport=httpx.MockTransport(handler),
    )
    assert ok == {
        "transcript": "We validated input with Django validators.",
        "source": "GROQ_WHISPER",
        "error": "",
    }


def test_evaluate_oral_answer_fallback_and_mocked_groq(monkeypatch):
    import json

    import httpx

    from agent.llm import evaluate_oral_answer

    monkeypatch.setenv("LLM_PROVIDER", "none")
    ev = "PY_CORE: score=85, level=INTERMEDIATE\nfinding backend/views.py:12"
    fb_ok = evaluate_oral_answer(
        "How does backend/views.py handle input validation?",
        (
            "In backend/views.py line 12 we validate input payloads with serializers and "
            "raise validation errors before saving to the database."
        ),
        ev,
    )
    assert fb_ok.source == "FALLBACK"
    assert fb_ok.score_0_100 >= 45
    assert fb_ok.verdict in {"PASS", "PARTIAL"}
    assert fb_ok.follow_up_question.endswith("?")

    fb_short = evaluate_oral_answer("Why?", "dunno", ev)
    assert fb_short.verdict == "NEEDS_REVIEW"

    payload = {
        "score_0_100": 88,
        "verdict": "PASS",
        "spoken_feedback": "Clear explanation referencing backend views and serializers.",
        "follow_up_question": "What happens when malformed JSON is sent",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(payload)}}]},
        )

    llm_res = evaluate_oral_answer(
        "How does backend/views.py handle input validation?",
        "We parse JSON via DRF serializers.",
        ev,
        provider="groq",
        api_key="test-key",
        transport=httpx.MockTransport(handler),
    )
    assert llm_res.source == "GROQ_LLM"
    assert llm_res.score_0_100 == 88
    assert llm_res.verdict == "PASS"
    assert llm_res.follow_up_question.endswith("?")
