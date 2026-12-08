import pytest

from skills.competency_engine import score_competencies
from skills.job_market import align_profiles, gap_severity


def _levels(**levels):
    return [
        {"code": c, "level": lvl, "score": lvl * 17.0, "signals": []} for c, lvl in levels.items()
    ]


def test_alignment_formula_and_gaps():
    scores = _levels(PY_CORE=3, OOP=2, API_DEV=1, DB_ENG=2, TESTING=0, SECURITY=2, DEVOPS=1)
    result = align_profiles(scores, profile_codes=["TN-JR-PY-BACKEND"])
    alignment = result["alignments"][0]
    # weights: PY .25 OOP .10 API .20 DB .15 TEST .15 SEC .10 DEVOPS .05
    expected = 100 * (0.25 + 0.10 + 0.20 * (1 / 3) + 0.15 + 0 + 0.10 + 0.05)
    assert alignment["alignment_score"] == pytest.approx(expected, abs=0.01)
    assert alignment["covered_requirements"] == 5 and alignment["total_requirements"] == 7
    gaps = {g["competency"]: g for g in result["gaps"]}
    assert set(gaps) == {"API_DEV", "TESTING"}
    assert gaps["API_DEV"]["severity"] == "MAJOR" and gaps["TESTING"]["severity"] == "MAJOR"
    assert gaps["API_DEV"]["priority"] == pytest.approx(0.2 * 2 / 5)
    assert "level 3" in gaps["API_DEV"]["explanation"] and gaps["API_DEV"]["recommendations"]


def test_market_filter_and_sorting():
    result = align_profiles(_levels(PY_CORE=5), markets=["EU"])
    assert {a["market"] for a in result["alignments"]} == {"EU"}
    scores = [a["alignment_score"] for a in result["alignments"]]
    assert scores == sorted(scores, reverse=True)
    priorities = [g["priority"] for g in result["gaps"]]
    assert priorities == sorted(priorities, reverse=True)


def test_full_coverage_has_no_gaps():
    result = align_profiles(
        _levels(
            **dict.fromkeys(
                [
                    "PY_CORE",
                    "OOP",
                    "SW_ARCH",
                    "API_DEV",
                    "DB_ENG",
                    "TESTING",
                    "SECURITY",
                    "DEVOPS",
                    "AI_ENG",
                ],
                5,
            )
        )
    )
    assert result["gaps"] == [] and all(a["alignment_score"] == 100 for a in result["alignments"])


@pytest.mark.parametrize(
    ("gap", "severity"), [(1, "MINOR"), (2, "MAJOR"), (3, "CRITICAL"), (5, "CRITICAL")]
)
def test_gap_severity(gap, severity):
    assert gap_severity(gap) == severity


def test_end_to_end_from_report(good_report):
    scores = score_competencies(good_report)["competencies"]
    result = align_profiles(scores)
    assert len(result["alignments"]) == 8
    assert "not represent measured labour-market statistics" in result["dataset_notice"].lower()
