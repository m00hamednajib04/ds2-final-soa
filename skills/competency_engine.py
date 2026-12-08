"""Deterministic, explainable mapping from evaluation evidence to competency scores.

score(competency) = 100 * Σ weight_i * normalised_signal_i   (weights sum to 1)

Normalisation modes (declared per signal in data/competencies.json):
* ``ratio``   value already in [0, 1]
* ``cap``     min(value / cap, 1)
* ``boolean`` 1 if value > 0 else 0
* ``inverse`` 1 at value <= good, 0 at value >= bad, linear in between; multiplied by the
  *evidence factor* min(loc / 200, 1) because "no problems found" in a tiny codebase is weak
  evidence.
"""

from __future__ import annotations

from skills.datasets import CompetencyDef, Taxonomy, load_taxonomy

EVIDENCE_LOC = 200
SEVERITY_WEIGHT = {"HIGH": 5.0, "MEDIUM": 2.0, "LOW": 0.5, "INFO": 0.0}


def _ratio(a: float, b: float) -> float:
    return a / b if b else 0.0


def derive_metrics(report: dict) -> dict[str, float]:
    """Raw evaluator metrics plus the derived metrics referenced by the taxonomy."""
    m = {k: float(v) for k, v in report["metrics"].items()}
    findings = report.get("findings", [])
    security = [f for f in findings if f["category"] == "SECURITY"]
    tests = report.get("tests", {})
    loc = m.get("loc", 0.0)
    m.update(
        {
            "functions_per_module": _ratio(m.get("functions", 0), m.get("modules", 0)),
            "idiom_density": _ratio(
                m.get("comprehensions", 0)
                + m.get("context_managers", 0)
                + m.get("decorated_functions", 0),
                m.get("functions", 0),
            ),
            "inheritance_ratio": _ratio(m.get("classes_with_inheritance", 0), m.get("classes", 0)),
            "methods_per_class": _ratio(m.get("methods", 0), m.get("classes", 0)),
            "oop_features": m.get("abstract_classes", 0)
            + m.get("dataclasses", 0)
            + m.get("properties", 0),
            "long_function_ratio": _ratio(m.get("long_functions", 0), m.get("functions", 0)),
            "web_frameworks": m.get("web_libs", 0),
            "api_frameworks": m.get("api_libs", 0),
            "sql_injection_findings": float(sum(f["rule_id"] == "TSK-S108" for f in security)),
            "high_security_findings": float(sum(f["severity"] == "HIGH" for f in security)),
            "security_risk_per_kloc": sum(SEVERITY_WEIGHT[f["severity"]] for f in security)
            / max(loc / 1000.0, 0.1),
            "tests_executed": 1.0 if tests.get("collected", 0) > 0 else 0.0,
            "tests_passed_ratio": _ratio(tests.get("passed", 0), tests.get("collected", 0)),
        }
    )
    return {k: round(v, 4) for k, v in m.items()}


def normalise(signal, value: float, evidence_factor: float) -> float:
    if signal.mode == "ratio":
        return max(0.0, min(value, 1.0))
    if signal.mode == "cap":
        return max(0.0, min(value / signal.cap, 1.0))
    if signal.mode == "boolean":
        return 1.0 if value > 0 else 0.0
    # inverse
    if value <= signal.good:
        raw = 1.0
    elif value >= signal.bad:
        raw = 0.0
    else:
        raw = (signal.bad - value) / (signal.bad - signal.good)
    return raw * evidence_factor


def level_for(score: float, taxonomy: Taxonomy) -> int:
    level = 0
    for band in sorted(taxonomy.level_bands, key=lambda b: b.min_score):
        if score >= band.min_score:
            level = band.level
    return level


def score_competency(comp: CompetencyDef, metrics: dict, taxonomy: Taxonomy) -> dict:
    loc = metrics.get("loc", 0.0)
    evidence_factor = min(loc / EVIDENCE_LOC, 1.0)
    signals = []
    total = 0.0
    for s in comp.signals:
        value = metrics.get(s.metric, 0.0)
        norm = normalise(s, value, evidence_factor) if loc > 0 else 0.0
        contribution = 100 * s.weight * norm
        total += contribution
        signals.append(
            {
                "signal": s.id,
                "metric": s.metric,
                "value": value,
                "mode": s.mode,
                "normalised": round(norm, 4),
                "weight": s.weight,
                "contribution": round(contribution, 2),
            }
        )
    score = round(total, 2)
    return {
        "code": comp.code,
        "name": comp.name,
        "score": score,
        "level": level_for(score, taxonomy),
        "evidence_factor": round(evidence_factor, 3),
        "signals": signals,
    }


def score_competencies(report: dict, taxonomy: Taxonomy | None = None) -> dict:
    taxonomy = taxonomy or load_taxonomy()
    metrics = derive_metrics(report)
    return {
        "taxonomy_version": taxonomy.version,
        "competencies": [score_competency(c, metrics, taxonomy) for c in taxonomy.competencies],
        "derived_metrics": metrics,
    }
