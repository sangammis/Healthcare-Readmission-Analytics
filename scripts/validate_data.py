"""Run Phase 1 CSV validation and fail on blocking data-contract violations."""
import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.data_foundation import write_validation_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/raw/diabetes_130_raw.csv")
    parser.add_argument("--output", default="reports/data_validation.json")
    args = parser.parse_args()

    report = write_validation_report(args.input, args.output)
    print(
        f"Validated {report['row_count']:,} rows and "
        f"{report['column_count']} columns"
    )
    print(f"Validation status: {report['validation_status']}")
    print(f"Report written to {Path(args.output)}")
    print("Target labels:", report["target_label_counts_including_missing"])

    for warning in report["warnings"]:
        print(f"WARNING: {warning}")
    for issue in report["blocking_issues"]:
        print(f"ERROR: {issue}")

    if report["validation_status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
