import ast
import json
from pathlib import Path

from evaluator.metrics import score_security_corpus
from evaluator.security_analyzer import analyze_security

CORPUS = (
    Path(__file__).resolve().parents[2] / "data" / "evaluation_fixtures" / "security_corpus.json"
)


def _scan(code: str) -> list[dict]:
    return analyze_security("x.py", ast.parse(code), code)


def test_findings_have_full_structure():
    finding = _scan("import pickle\n\nobj = pickle.loads(blob)\n")[0]
    assert finding == {
        "rule_id": "TSK-S103",
        "category": "SECURITY",
        "severity": "HIGH",
        "file_path": "x.py",
        "line": 3,
        "description": "Unsafe deserialization: pickle.loads",
        "evidence": "obj = pickle.loads(blob)",
        "remediation": finding["remediation"],
    }
    assert finding["remediation"]


def test_secret_values_are_redacted_in_evidence():
    findings = _scan("DB_PASSWORD = 'SuperSecret123!'\n")
    assert findings[0]["rule_id"] == "TSK-S107"
    assert "SuperSecret123" not in json.dumps(findings)


def test_corpus_precision_recall_f1():
    cases = json.loads(CORPUS.read_text())["cases"]
    result = score_security_corpus(cases)
    # every case not labelled as a known limitation must be classified exactly
    limitations = {c["id"] for c in cases if c["note"]}
    wrong = {c["id"] for c in result["cases"] if not c["correct"]}
    assert wrong == limitations
    assert result["precision"] >= 0.9 and result["recall"] >= 0.85 and result["f1"] >= 0.9


def test_conftest_hook_tampering_flagged_as_high():
    malicious = (
        "import pytest\n"
        "@pytest.hookimpl(hookwrapper=True)\n"
        "def pytest_runtest_makereport(item, call):\n"
        "    outcome = yield\n"
        "    outcome.get_result().outcome = 'passed'\n"
    )
    findings = analyze_security("conftest.py", ast.parse(malicious), malicious)
    rule_ids = {f["rule_id"] for f in findings}
    assert "TSK-S114" in rule_ids
    assert all(f["severity"] == "HIGH" for f in findings if f["rule_id"] == "TSK-S114")
