import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

import numpy as np
import pytest

from app.prediction import predict_batch


class DummyModel:
    pass


class DummyPreprocessor:
    transformers_ = [
        ("numeric", None, ["age"]),
        ("categorical", None, ["gender"]),
    ]


class DummyPipeline:
    named_steps = {
        "preprocessor": DummyPreprocessor(),
        "model": DummyModel(),
    }

    def predict_proba(self, frame):
        assert list(frame.columns) == ["age", "gender"]
        return np.array([[0.2, 0.8], [0.7, 0.3]])[: len(frame)]


def test_prediction_filters_unapproved_columns_and_returns_thresholded_output(monkeypatch):
    artifact = {
        "pipeline": DummyPipeline(),
        "model_name": "test-model",
        "threshold": 0.5,
        "feature_columns": ["age", "gender"],
    }
    monkeypatch.setattr("app.prediction._load_model_artifact", lambda: artifact)
    result = predict_batch([
        {"age": 65, "gender": "F", "patient_nbr": 123, "readmitted": "<30"},
        {"age": 40, "gender": "M", "encounter_id": 456},
    ])
    assert result["model_name"] == "test-model"
    assert result["predictions"][0]["early_readmission_class"] == 1
    assert result["predictions"][1]["early_readmission_class"] == 0
    assert result["score_type"] == "uncalibrated_probability"


def test_prediction_rejects_missing_model_features(monkeypatch):
    artifact = {
        "pipeline": DummyPipeline(),
        "model_name": "test-model",
        "threshold": 0.5,
        "feature_columns": ["age", "gender"],
    }
    monkeypatch.setattr("app.prediction._load_model_artifact", lambda: artifact)
    with pytest.raises(ValueError, match="missing required model features"):
        predict_batch([{"age": 65}])


def test_prediction_rejects_empty_or_oversized_batches():
    with pytest.raises(ValueError):
        predict_batch([])
    with pytest.raises(ValueError):
        predict_batch([{}] * 501)

def test_prediction_allows_missing_numeric_values(monkeypatch):
    artifact = {
        "pipeline": DummyPipeline(),
        "model_name": "test-model",
        "threshold": 0.5,
        "feature_columns": ["age", "gender"],
    }
    monkeypatch.setattr("app.prediction._load_model_artifact", lambda: artifact)

    result = predict_batch([{"age": None, "gender": "F"}])

    assert len(result["predictions"]) == 1


@pytest.mark.parametrize("invalid_age", ["not-a-number", float("inf"), float("-inf")])
def test_prediction_rejects_invalid_numeric_values(monkeypatch, invalid_age):
    artifact = {
        "pipeline": DummyPipeline(),
        "model_name": "test-model",
        "threshold": 0.5,
        "feature_columns": ["age", "gender"],
    }
    monkeypatch.setattr("app.prediction._load_model_artifact", lambda: artifact)

    with pytest.raises(ValueError):
        predict_batch([{"age": invalid_age, "gender": "F"}])


def test_prediction_supports_multiple_records(monkeypatch):
    artifact = {
        "pipeline": DummyPipeline(),
        "model_name": "test-model",
        "threshold": 0.5,
        "feature_columns": ["age", "gender"],
    }
    monkeypatch.setattr("app.prediction._load_model_artifact", lambda: artifact)

    result = predict_batch([
        {"age": 65, "gender": "F"},
        {"age": 40, "gender": "M"},
    ])

    assert len(result["predictions"]) == 2
    assert result["predictions"][0]["row_index"] == 0
    assert result["predictions"][1]["row_index"] == 1

def test_prediction_imputes_missing_numeric_values_with_fitted_pipeline(monkeypatch):
    training_data = pd.DataFrame({
        "age": [30, 40, 50, 60],
        "gender": ["F", "M", "F", "M"],
    })
    target = [0, 0, 1, 1]

    preprocessor = ColumnTransformer([
        ("numeric", Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]), ["age"]),
        ("categorical", Pipeline([
            ("imputer", SimpleImputer(strategy="constant", fill_value="Unknown")),
            ("onehot", OneHotEncoder(handle_unknown="ignore")),
        ]), ["gender"]),
    ])

    pipeline = Pipeline([
        ("preprocessor", preprocessor),
        ("model", LogisticRegression()),
    ])

    pipeline.fit(training_data, target)

    artifact = {
        "pipeline": pipeline,
        "model_name": "test-model",
        "threshold": 0.5,
        "feature_columns": ["age", "gender"],
    }

    monkeypatch.setattr(
        "app.prediction._load_model_artifact",
        lambda: artifact,
    )

    result = predict_batch([{"age": None, "gender": "F"}])

    assert len(result["predictions"]) == 1
    assert 0 <= result["predictions"][0]["model_score"] <= 1
