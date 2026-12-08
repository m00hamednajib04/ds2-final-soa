"""Precision / recall / F1 helpers (no sklearn dependency inside the evaluator image)."""

from __future__ import annotations


def prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def score_security_corpus(cases: list[dict]) -> dict:
    """Evaluate the security analyzer on labelled snippets (rule-level matching)."""
    import ast

    from evaluator.security_analyzer import analyze_security

    tp = fp = fn = 0
    per_case = []
    for case in cases:
        tree = ast.parse(case["code"])
        detected = {f["rule_id"] for f in analyze_security("snippet.py", tree, case["code"])}
        expected = set(case["expected"])
        c_tp, c_fp, c_fn = (
            len(detected & expected),
            len(detected - expected),
            len(expected - detected),
        )
        tp, fp, fn = tp + c_tp, fp + c_fp, fn + c_fn
        per_case.append(
            {
                "id": case["id"],
                "expected": sorted(expected),
                "detected": sorted(detected),
                "correct": detected == expected,
            }
        )
    return {**prf(tp, fp, fn), "cases": per_case}
