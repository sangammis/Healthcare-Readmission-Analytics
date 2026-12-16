"""Backward-compatible entry point for the corrected readmission benchmark.

The former implementation mapped missing labels to the negative class, included
patient/encounter identifiers as predictors and split at encounter level. This
entry point now delegates to the validated patient-grouped benchmark instead.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.model_benchmark import run_benchmark


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        default=str(PROJECT_ROOT / "data/raw/diabetes_130_raw.csv"),
    )
    parser.add_argument(
        "--output",
        default=str(PROJECT_ROOT / "reports/model_benchmark.json"),
    )
    parser.add_argument(
        "--model-output",
        default=str(PROJECT_ROOT / "reports/best_readmission_model.joblib"),
    )
    args = parser.parse_args()

    report = run_benchmark(args.input, args.output, args.model_output)
    print(json.dumps({
        "models_benchmarked": len(report["models"]),
        "selected_model": report["selected_model"],
        "selected_model_test_metrics": report["selected_model_test_metrics"],
        "report": args.output,
        "model_artifact": args.model_output,
    }, indent=2))


if __name__ == "__main__":
    main()
