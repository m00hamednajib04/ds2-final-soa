import pytest

from evaluator.pipeline import evaluate_archive
from tests.fixtures import zip_repository


def _with_tests(report: dict, collected: int, passed: int) -> dict:
    status = "PASSED" if passed == collected else "FAILED"
    tests = {**report["tests"], "collected": collected, "passed": passed, "status": status}
    tests["failed"] = collected - passed
    report = {**report, "tests": tests}
    return report


@pytest.fixture(scope="session")
def good_report():
    # Tests results injected as the Linux sandbox would report them (4/4 passed).
    report = evaluate_archive(zip_repository("good_library"), run_test_suite=False)
    return _with_tests(report, 4, 4)


@pytest.fixture(scope="session")
def vulnerable_report():
    report = evaluate_archive(zip_repository("vulnerable_app"), run_test_suite=False)
    return _with_tests(report, 3, 2)
