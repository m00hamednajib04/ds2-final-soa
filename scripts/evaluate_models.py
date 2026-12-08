"""Compute the reported evaluation metrics and write reports/ml_metrics.json."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluator.metrics import score_security_corpus  # noqa: E402
from skills.anomaly import evaluate  # noqa: E402


def main() -> None:
    corpus = json.loads((ROOT / "data/evaluation_fixtures/security_corpus.json").read_text())
    security = score_security_corpus(corpus["cases"])
    report = {
        "security_analyzer": {k: v for k, v in security.items() if k != "cases"}
        | {"misclassified": [c for c in security["cases"] if not c["correct"]]},
        "anomaly_detector": evaluate(),
        "notice": "Synthetic, hand-labelled datasets. Metrics are not claims about real code.",
    }
    out = ROOT / "reports" / "ml_metrics.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
