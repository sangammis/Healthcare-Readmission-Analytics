import json
from decimal import Decimal
from pathlib import Path

from scripts.score_llm_evaluation import _normalized, score


def test_numeric_normalization_preserves_meaningful_differences():
    assert _normalized(1) == _normalized(1.0) == _normalized(Decimal("1.00"))
    assert _normalized(Decimal("0.1")) == _normalized(0.1)
    assert _normalized(1) != _normalized(1.0001)
    assert _normalized(True) != _normalized(1)
    assert _normalized(None) == _normalized(float("nan")) == _normalized(Decimal("NaN"))
    assert _normalized({"x": None}) != _normalized({})


def test_offline_scoring_counts_missing_and_ignores_row_order():
    cases = json.loads(
        (Path(__file__).resolve().parents[1] / "evaluation/llm_cases.json").read_text()
    )
    first = cases["analytics"][0]
    responses = {
        "rag": {
            "rag-target": {
                "answer_correct": True,
                "citations_supported": True,
                "sources": ["data_contract-123456.md"],
            }
        },
        "analytics": {first["id"]: {"rows": list(reversed(first["expected_rows"]))}},
    }
    result = score(cases, responses)
    assert result["rag_answer_correct"] == 1
    assert result["rag_citations_supported"] == 1
    assert result["rag_expected_sources_present"] == 1
    assert result["analytics_exact_result_matches"] == 1
    assert result["rag_cases"] == len(cases["rag"])
