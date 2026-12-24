"""Synthetic tests for per-record TreeSHAP prediction explanations."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBClassifier

from app import prediction


@pytest.fixture
def fitted_artifact(monkeypatch):
    features = pd.DataFrame({
        "count": [0, 1, 2, 3, 4, 5, 6, 7],
        "group": ["A", "B"] * 4,
    })
    preprocessor = ColumnTransformer([
        ("numeric", SimpleImputer(strategy="median"), ["count"]),
        ("categorical", Pipeline([
            ("imputer", SimpleImputer(strategy="constant", fill_value="Unknown")),
            ("onehot", OneHotEncoder(handle_unknown="ignore")),
        ]), ["group"]),
    ])
    pipeline = Pipeline([
        ("preprocessor", preprocessor),
        ("model", XGBClassifier(
            n_estimators=4, max_depth=2, n_jobs=2,
            objective="binary:logistic", random_state=42,
        )),
    ])
    pipeline.fit(features, [0, 0, 0, 0, 1, 1, 1, 1])
    artifact = {
        "pipeline": pipeline, "model_name": "XGBoost", "threshold": 0.5,
        "feature_columns": ["count", "group"],
    }
    monkeypatch.setattr(prediction, "_load_model_artifact", lambda: artifact)
    return artifact


def test_tree_shap_contributions_match_model_margin(fitted_artifact):
    record = {"count": 6, "group": "A"}
    result = prediction.explain_prediction(record, top_k=1)
    pipeline = fitted_artifact["pipeline"]
    matrix = pipeline.named_steps["preprocessor"].transform(pd.DataFrame([record]))
    margin = pipeline.named_steps["model"].predict(matrix, output_margin=True)[0]
    total = (
        result["base_value"] + result["other_contribution"]
        + sum(x["contribution"] for x in result["contributions"])
    )
    assert result["output_scale"] == "log_odds"
    assert len(result["contributions"]) == 1
    assert total == pytest.approx(float(margin), abs=1e-5)
    assert result["model_output"] == pytest.approx(float(margin), abs=1e-5)


def test_explanation_uses_prediction_feature_validation(fitted_artifact):
    with pytest.raises(ValueError, match="missing required model features"):
        prediction.explain_prediction({"count": 1})
    with pytest.raises(ValueError, match="invalid values"):
        prediction.explain_prediction({"count": "invalid", "group": "A"})
    result = prediction.explain_prediction({"count": None, "group": "A"})
    assert np.isfinite(result["model_output"])


def test_explanation_normalizes_missing_markers(fitted_artifact):
    expected = prediction.explain_prediction({"count": 2, "group": None})
    for value in ("", "   ", "?", " ? "):
        actual = prediction.explain_prediction({"count": 2, "group": value})
        assert actual == expected


def test_explanation_rejects_invalid_top_k(fitted_artifact):
    with pytest.raises(ValueError, match="top_k"):
        prediction.explain_prediction({"count": 1, "group": "A"}, top_k=0)


def test_batch_route_returns_requested_explanation(fitted_artifact, monkeypatch):
    from app import main
    from fastapi import HTTPException

    monkeypatch.setattr(main, "settings", SimpleNamespace(prediction_enabled=True))
    records = [{"count": 1, "group": "A"}, {"count": 6, "group": "B"}]
    result = main.predict_readmission_batch(
        main.BatchPredictionRequest(records=records, explain_row=1),
        {"username": "test"},
    )
    assert result["explanation"]["row_index"] == 1
    assert len(result["predictions"]) == 2
    with pytest.raises(HTTPException) as caught:
        main.predict_readmission_batch(
            main.BatchPredictionRequest(records=records, explain_row=2),
            {"username": "test"},
        )
    assert caught.value.status_code == 422


def test_concurrent_prediction_results_match_serial(fitted_artifact):
    records = [
        {"count": 1, "group": "A"},
        {"count": 6, "group": "B"},
    ]
    expected = [prediction.predict_batch([record]) for record in records]
    with ThreadPoolExecutor(max_workers=2) as pool:
        actual = list(pool.map(lambda record: prediction.predict_batch([record]), records))
    assert actual == expected
