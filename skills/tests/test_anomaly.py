from skills.anomaly import CONTAMINATION, Z_THRESHOLD, default_detector, evaluate
from skills.competency_engine import derive_metrics


def test_held_out_metrics_are_reported():
    result = evaluate()
    for key in ("isolation_forest", "zscore_baseline", "production_rule"):
        assert {"precision", "recall", "f1"} <= set(result[key])
    assert result["test_anomalies"] > 0 and result["production_rule"]["recall"] >= 0.8
    best = result["validation_top3"][0]
    assert (best["contamination"], best["z"]) == (
        CONTAMINATION,
        Z_THRESHOLD,
    )  # documented selection


def test_fixture_verdicts(good_report, vulnerable_report):
    detector = default_detector()
    good = detector.score_metrics(derive_metrics(good_report))
    assert good["is_anomaly"] is False, good
    # The vulnerable fixture concentrates ~370 risk points per KLOC: flagged for review.
    bad = detector.score_metrics(derive_metrics(vulnerable_report))
    assert bad["is_anomaly"] is True
    assert bad["most_unusual_feature"] == "security_risk_per_kloc"


def test_bulk_generated_code_is_flagged(good_report):
    metrics = derive_metrics(good_report) | {
        "loc": 40000,
        "functions": 8,
        "avg_function_length": 400,
    }
    verdict = default_detector().score_metrics(metrics)
    assert verdict["is_anomaly"] is True
    assert verdict["most_unusual_feature"] in {"loc", "avg_function_length", "functions"}
