import sys

import pytest

from evaluator.pipeline import evaluate_archive, report_digest
from tests.fixtures import zip_repository


@pytest.fixture(scope="module")
def good():
    return evaluate_archive(zip_repository("good_library"), run_test_suite=False)


@pytest.fixture(scope="module")
def vulnerable():
    return evaluate_archive(zip_repository("vulnerable_app"), run_test_suite=False)


def _rules(report, category=None):
    return {f["rule_id"] for f in report["findings"] if category in (None, f["category"])}


def test_good_repository_report(good):
    m = good["metrics"]
    assert m["syntax_errors"] == 0 and m["syntax_valid_ratio"] == 1.0
    assert m["classes"] == 7 and m["dataclasses"] == 2 and m["abstract_classes"] == 1
    assert m["test_functions"] == 4 and m["assert_statements"] >= 3
    assert m["type_hint_ratio"] == 1.0 and m["import_cycles"] == 0
    assert m["has_dockerfile"] == 1 and m["has_ci"] == 1
    assert m["database_libs"] == 1  # sqlite3
    assert not _rules(good, "SECURITY")
    assert good["tests"]["status"] == "SKIPPED"


def test_vulnerable_repository_report(vulnerable):
    security = _rules(vulnerable, "SECURITY")
    assert {
        "TSK-S101",
        "TSK-S103",
        "TSK-S104",
        "TSK-S105",
        "TSK-S106",
        "TSK-S107",
        "TSK-S108",
        "TSK-S109",
        "TSK-S110",
        "TSK-S111",
        "TSK-S113",
    } <= security
    arch = _rules(vulnerable)
    assert {"TSK-A200", "TSK-A201", "TSK-A203", "TSK-A205", "TSK-A206", "TSK-T303"} <= arch
    assert vulnerable["metrics"]["syntax_errors"] == 1
    assert vulnerable["findings"][0]["severity"] == "HIGH"  # sorted by severity
    for f in vulnerable["findings"]:
        assert {
            "rule_id",
            "severity",
            "file_path",
            "line",
            "description",
            "evidence",
            "remediation",
        } <= set(f)


def test_reports_are_distinguishable_and_reproducible(good, vulnerable):
    assert good["report_digest"] != vulnerable["report_digest"]
    again = evaluate_archive(zip_repository("good_library"), run_test_suite=False)
    assert again["report_digest"] == good["report_digest"]
    assert again == good
    assert report_digest(good) == good["report_digest"]


def test_missing_tests_finding():
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("calc.py", "def add(a, b):\n    return a + b\n")
    report = evaluate_archive(buf.getvalue(), run_test_suite=True)
    assert "TSK-T301" in _rules(report)
    assert report["tests"]["status"] == "NO_TESTS"


@pytest.mark.skipif(sys.platform == "linux", reason="non-Linux behaviour")
def test_tests_are_skipped_without_sandbox():
    report = evaluate_archive(zip_repository("good_library"), run_test_suite=True)
    assert report["tests"]["status"] == "SKIPPED"
    assert "sandbox unavailable" in report["tests"]["output_tail"]
