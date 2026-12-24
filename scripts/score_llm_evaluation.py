"""Score recorded LLM outputs offline. No model or database connections are made."""
import argparse
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path


def _source_matches(source: str, expected: str) -> bool:
    stem = Path(source).stem
    return stem == expected or stem.startswith(expected + "-")


def _normalized(value):
    """Canonicalize JSON-like values without rounding distinct numbers."""
    if value is None:
        return ("null",)
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, (int, float, Decimal)):
        number = Decimal(str(value))
        if number.is_nan():
            return ("null",)
        return ("number", number)
    if isinstance(value, dict):
        return ("object", tuple(sorted((key, _normalized(item)) for key, item in value.items())))
    if isinstance(value, list):
        return ("array", tuple(_normalized(item) for item in value))
    return ("value", value)


def score(cases: dict, responses: dict) -> dict:
    """Score recorded responses. RAG judgments are supplied by a human reviewer."""
    rag = cases["rag"]
    analytics = cases["analytics"]
    rag_responses = responses.get("rag", {})
    analytics_responses = responses.get("analytics", {})
    correct = supported = source_matches = 0
    for case in rag:
        answer = rag_responses.get(case["id"], {})
        correct += answer.get("answer_correct") is True
        supported += answer.get("citations_supported") is True
        sources = answer.get("sources", [])
        source_matches += all(
            any(_source_matches(source, expected) for source in sources)
            for expected in case["expected_sources"]
        )

    def row_counts(rows):
        return Counter(_normalized(row) for row in rows)

    matches = 0
    for case in analytics:
        answer = analytics_responses.get(case["id"], {})
        rows = answer.get("rows")
        if isinstance(rows, list) and row_counts(rows) == row_counts(case["expected_rows"]):
            matches += 1
    return {
        "rag_cases": len(rag),
        "rag_answer_correct": correct,
        "rag_citations_supported": supported,
        "rag_expected_sources_present": source_matches,
        "analytics_cases": len(analytics),
        "analytics_exact_result_matches": matches,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=Path("evaluation/llm_cases.json"))
    parser.add_argument("--responses", type=Path, required=True)
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"), parse_float=Decimal)
    responses = json.loads(args.responses.read_text(encoding="utf-8"), parse_float=Decimal)
    print(json.dumps(score(cases, responses), indent=2))


if __name__ == "__main__":
    main()
