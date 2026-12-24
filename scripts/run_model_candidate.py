"""Train into a new candidate directory. Never promote a serving model."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.model_benchmark import run_benchmark


def run_candidate(input_path, output_root, run_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", run_id):
        raise ValueError("Invalid candidate run ID")
    root = Path(output_root).resolve()
    if root == (PROJECT_ROOT / "reports").resolve():
        raise ValueError("Use a separate candidate directory")
    destination = root / run_id
    destination.mkdir(parents=True, exist_ok=False)
    model = destination / "candidate_model.joblib"
    report = destination / "benchmark.json"
    # A failed run stays isolated for inspection. It is never promoted.
    result = run_benchmark(input_path, report, model, track=False)
    digest = hashlib.sha256()
    with model.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    (destination / "candidate_manifest.json").write_text(json.dumps({
        "run_id": run_id, "model_sha256": digest.hexdigest(),
        "selected_model": result["selected_model"], "promotion_status": "not_promoted",
    }, indent=2), encoding="utf-8")
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    print(f"Candidate written to {run_candidate(args.input, args.output_root, args.run_id)}")


if __name__ == "__main__":
    main()
