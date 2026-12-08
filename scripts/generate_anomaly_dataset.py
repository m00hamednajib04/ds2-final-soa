"""Generate the seeded, labelled SYNTHETIC evaluation-metrics dataset for the anomaly detector.

Normal samples imitate plausible student repositories; anomalies imitate four suspicious
patterns (bulk/generated code, pathological complexity, hollow repos gaming tests,
minified/obfuscated code). Labels are known by construction. Not real student data.
"""

import json
import random
from pathlib import Path

OUT = (
    Path(__file__).resolve().parent.parent / "data" / "evaluation_fixtures" / "anomaly_dataset.json"
)
SEED = 42


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def normal(rng: random.Random) -> dict:
    functions = rng.randint(3, 120)
    loc = int(functions * rng.uniform(5, 22))
    avg_c = rng.uniform(1.2, 5.5)
    return {
        "loc": loc,
        "functions": functions,
        "avg_complexity": round(avg_c, 2),
        "max_complexity": int(clamp(avg_c * rng.uniform(1.5, 4.0), 1, 22)),
        "test_ratio": round(rng.uniform(0.0, 1.5), 3),
        "tests_passed_ratio": round(rng.choice([1.0, 1.0, 1.0, rng.uniform(0.5, 1.0), 0.0]), 3),
        "security_risk_per_kloc": round(
            rng.choice([0, 0, 0, rng.uniform(0, 10), rng.uniform(0, 60)]), 2
        ),
        "type_hint_ratio": round(rng.uniform(0, 1), 3),
        "docstring_ratio": round(rng.uniform(0, 1), 3),
        "avg_function_length": round(rng.uniform(3, 22), 2),
    }


def anomaly(rng: random.Random, kind: str) -> dict:
    base = normal(rng)
    if kind == "bulk_generated":
        base.update(loc=rng.randint(15000, 60000), functions=rng.randint(5, 30))
        base["avg_function_length"] = round(rng.uniform(120, 600), 2)
    elif kind == "pathological_complexity":
        base.update(
            avg_complexity=round(rng.uniform(18, 40), 2), max_complexity=rng.randint(60, 150)
        )
    elif kind == "hollow_test_gaming":
        base.update(loc=rng.randint(5, 40), functions=rng.randint(1, 3))
        base.update(test_ratio=round(rng.uniform(8, 25), 2), tests_passed_ratio=1.0)
    elif kind == "minified":
        base.update(avg_function_length=round(rng.uniform(250, 900), 2))
        base.update(docstring_ratio=0.0, type_hint_ratio=0.0)
    return base


def main() -> None:
    rng = random.Random(SEED)
    samples = [{"label": 0, "kind": "normal", "features": normal(rng)} for _ in range(400)]
    kinds = ["bulk_generated", "pathological_complexity", "hollow_test_gaming", "minified"]
    samples += [
        {"label": 1, "kind": k, "features": anomaly(rng, k)} for k in kinds for _ in range(10)
    ]
    rng.shuffle(samples)
    OUT.write_text(
        json.dumps(
            {
                "version": "1.0.0",
                "seed": SEED,
                "notice": "Synthetic labelled data (scripts/generate_anomaly_dataset.py)",
                "samples": samples,
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"wrote {len(samples)} samples to {OUT}")


if __name__ == "__main__":
    main()
