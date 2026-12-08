import pytest

from skills.competency_engine import derive_metrics, level_for, score_competencies
from skills.datasets import load_job_profiles, load_taxonomy


def _by_code(result):
    return {c["code"]: c for c in result["competencies"]}


def test_datasets_are_valid_and_versioned():
    taxonomy, profiles = load_taxonomy(), load_job_profiles()
    assert taxonomy.version == "1.0.0" and len(taxonomy.competencies) == 9
    assert {p.market for p in profiles.profiles} == {"TN", "EU"}
    for profile in profiles.profiles:
        assert sum(r.weight for r in profile.requirements) == pytest.approx(1.0)


def test_score_is_sum_of_explained_contributions(good_report):
    for comp in score_competencies(good_report)["competencies"]:
        assert comp["score"] == pytest.approx(
            sum(s["contribution"] for s in comp["signals"]), abs=0.05
        )
        assert 0 <= comp["score"] <= 100 and 0 <= comp["level"] <= 5
        assert sum(s["weight"] for s in comp["signals"]) == pytest.approx(1.0)


def test_good_repo_scores_higher_where_evidence_differs(good_report, vulnerable_report):
    good, bad = (
        _by_code(score_competencies(good_report)),
        _by_code(score_competencies(vulnerable_report)),
    )
    assert good["OOP"]["score"] > bad["OOP"]["score"]
    assert good["TESTING"]["score"] > bad["TESTING"]["score"]
    assert good["DEVOPS"]["score"] > bad["DEVOPS"]["score"]
    assert good["DB_ENG"]["level"] >= 2  # sqlite3 with parameterised queries
    sec_bad = {s["signal"]: s for s in bad["SECURITY"]["signals"]}
    assert sec_bad["finding_density"]["normalised"] == 0.0
    assert sec_bad["high_severity"]["normalised"] == 0.0


def test_scoring_is_deterministic(good_report):
    assert score_competencies(good_report) == score_competencies(good_report)


def test_evidence_factor_limits_inverse_signals_for_tiny_code(good_report):
    tiny = {**good_report, "metrics": {**good_report["metrics"], "loc": 20}, "findings": []}
    sec = _by_code(score_competencies(tiny))["SECURITY"]
    assert sec["evidence_factor"] == 0.1
    assert sec["score"] <= 10


def test_empty_repository_scores_zero(good_report):
    empty = {**good_report, "metrics": dict.fromkeys(good_report["metrics"], 0), "findings": []}
    assert all(c["score"] == 0 for c in score_competencies(empty)["competencies"])


def test_derived_metrics(vulnerable_report):
    m = derive_metrics(vulnerable_report)
    assert m["sql_injection_findings"] == 1 and m["high_security_findings"] >= 5
    assert m["tests_passed_ratio"] == pytest.approx(2 / 3, abs=1e-3)


@pytest.mark.parametrize(
    ("score", "level"), [(0, 0), (9.99, 0), (10, 1), (49.9, 2), (50, 3), (85, 5)]
)
def test_level_bands(score, level):
    assert level_for(score, load_taxonomy()) == level
