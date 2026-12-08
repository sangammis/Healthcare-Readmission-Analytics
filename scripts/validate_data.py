"""Run the Phase 1 CSV data validation and write a JSON report."""
import argparse
from pathlib import Path

from src.data_foundation import write_validation_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        default="data/raw/diabetes_130_raw.csv",
        help="Path to the source CSV",
    )
    parser.add_argument(
        "--output",
        default="reports/data_validation.json",
        help="Path for the JSON validation report",
    )
    args = parser.parse_args()
    report = write_validation_report(args.input, args.output)
    print(f"Validated {report['row_count']:,} rows and {report['column_count']} columns")
    print(f"Report written to {Path(args.output)}")
    print("Target labels:", report["target_label_counts_including_missing"])


if __name__ == "__main__":
    main()
