"""IsolationForest anomaly detector over evaluation metrics.

Purpose: flag evaluations whose metric profile is atypical (bulk-generated code, pathological
complexity, hollow repositories that game tests, minified code) so the agent routes them to a
reviewer with an explicit warning. It never changes competency scores.
Trained on a seeded SYNTHETIC labelled dataset; reported P/R/F1 describe that dataset only.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import f1_score, precision_score, recall_score

DATASET = (
    Path(__file__).resolve().parent.parent / "data" / "evaluation_fixtures" / "anomaly_dataset.json"
)
FEATURES = [
    "loc",
    "functions",
    "avg_complexity",
    "max_complexity",
    "test_ratio",
    "tests_passed_ratio",
    "security_risk_per_kloc",
    "type_hint_ratio",
    "docstring_ratio",
    "avg_function_length",
]
LOG_FEATURES = {"loc", "functions", "avg_function_length", "max_complexity", "test_ratio"}
CONTAMINATION = 0.1  # selected on the train-only validation split (validation_grid)
Z_THRESHOLD = 4.0
TRAIN_FRACTION = 0.7
RANDOM_STATE = 7


def features_from_metrics(metrics: dict) -> dict[str, float]:
    """Map derived evaluation metrics to the detector feature vector."""
    functions = float(metrics.get("functions", 0))
    return {
        "loc": float(metrics.get("loc", 0)),
        "functions": functions,
        "avg_complexity": float(metrics.get("avg_complexity", 0)),
        "max_complexity": float(metrics.get("max_complexity", 0)),
        "test_ratio": float(metrics.get("test_functions", 0)) / functions if functions else 0.0,
        "tests_passed_ratio": float(metrics.get("tests_passed_ratio", 0)),
        "security_risk_per_kloc": float(metrics.get("security_risk_per_kloc", 0)),
        "type_hint_ratio": float(metrics.get("type_hint_ratio", 0)),
        "docstring_ratio": float(metrics.get("docstring_ratio", 0)),
        "avg_function_length": float(metrics.get("avg_function_length", 0)),
    }


def _vector(features: dict) -> list[float]:
    return [
        math.log1p(max(features[f], 0.0)) if f in LOG_FEATURES else float(features[f])
        for f in FEATURES
    ]


def load_dataset(path: Path = DATASET) -> tuple[np.ndarray, np.ndarray, list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))["samples"]
    X = np.array([_vector(s["features"]) for s in data])
    y = np.array([s["label"] for s in data])
    return X, y, [s["kind"] for s in data]


class AnomalyDetector:
    def __init__(self) -> None:
        self.model = IsolationForest(
            n_estimators=200, contamination=CONTAMINATION, random_state=RANDOM_STATE
        )

    def fit(self, X: np.ndarray) -> AnomalyDetector:
        self.model.fit(X)
        self.mean, self.std = X.mean(axis=0), X.std(axis=0) + 1e-9
        return self

    def predict_forest(self, X: np.ndarray) -> np.ndarray:
        return (self.model.predict(X) == -1).astype(int)

    def predict_zscore(self, X: np.ndarray, threshold: float = Z_THRESHOLD) -> np.ndarray:
        return (np.abs((X - self.mean) / self.std) > threshold).any(axis=1).astype(int)

    def predict(self, X: np.ndarray) -> np.ndarray:
        """Production rule: IsolationForest OR any per-feature |z| > Z_THRESHOLD."""
        return self.predict_forest(X) | self.predict_zscore(X)

    def score_metrics(self, metrics: dict) -> dict:
        feats = features_from_metrics(metrics)
        x = np.array([_vector(feats)])
        score = float(self.model.score_samples(x)[0])
        z = np.abs((x[0] - self.mean) / self.std)
        return {
            "is_anomaly": bool(self.predict(x)[0]),
            "forest_flag": bool(self.predict_forest(x)[0]),
            "zscore_flag": bool(self.predict_zscore(x)[0]),
            "anomaly_score": round(-score, 4),
            "most_unusual_feature": FEATURES[int(z.argmax())],
            "features": {k: round(v, 4) for k, v in feats.items()},
            "model": f"IsolationForest(n=200, contamination={CONTAMINATION}, seed={RANDOM_STATE})"
            f" OR |z|>{Z_THRESHOLD}",
        }


def split(X, y, kinds):
    n_train = int(len(y) * TRAIN_FRACTION)
    return (X[:n_train], y[:n_train]), (X[n_train:], y[n_train:], kinds[n_train:])


@lru_cache
def default_detector() -> AnomalyDetector:
    X, y, kinds = load_dataset()
    (X_train, _), _ = split(X, y, kinds)
    return AnomalyDetector().fit(X_train)


def _prf(y_true, y_pred) -> dict:
    return {
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
    }


def validation_grid() -> list[dict]:
    """Hyper-parameter selection on the last 25% of the TRAINING split (test split untouched)."""
    X, y, kinds = load_dataset()
    (X_train, y_train), _ = split(X, y, kinds)
    n = int(len(y_train) * 0.75)
    X_fit, X_val, y_val = X_train[:n], X_train[n:], y_train[n:]
    rows = []
    for contamination in (0.03, 0.05, 0.08, 0.1):
        forest = IsolationForest(
            n_estimators=200, contamination=contamination, random_state=RANDOM_STATE
        ).fit(X_fit)
        f_pred = (forest.predict(X_val) == -1).astype(int)
        mean, std = X_fit.mean(axis=0), X_fit.std(axis=0) + 1e-9
        for z in (3.0, 4.0, 5.0):
            z_pred = (np.abs((X_val - mean) / std) > z).any(axis=1).astype(int)
            rows.append({"contamination": contamination, "z": z, **_prf(y_val, f_pred | z_pred)})
    return sorted(rows, key=lambda r: -r["f1"])


def evaluate() -> dict:
    """Held-out precision / recall / F1: IsolationForest, z-score baseline, production rule."""
    X, y, kinds = load_dataset()
    _, (X_test, y_test, kinds_test) = split(X, y, kinds)
    detector = default_detector()
    pred = detector.predict(X_test)
    per_kind = {}
    for kind in sorted(set(kinds_test)):
        idx = [i for i, k in enumerate(kinds_test) if k == kind]
        per_kind[kind] = {"n": len(idx), "flagged": int(pred[idx].sum())}
    return {
        "dataset": "data/evaluation_fixtures/anomaly_dataset.json (synthetic)",
        "train_size": int(len(y) - len(y_test)),
        "test_size": int(len(y_test)),
        "test_anomalies": int(y_test.sum()),
        "isolation_forest": _prf(y_test, detector.predict_forest(X_test)),
        "zscore_baseline": _prf(y_test, detector.predict_zscore(X_test)),
        "production_rule": _prf(y_test, pred),
        "per_kind_production_rule": per_kind,
        "selected": {"contamination": CONTAMINATION, "z_threshold": Z_THRESHOLD},
        "validation_top3": validation_grid()[:3],
    }
