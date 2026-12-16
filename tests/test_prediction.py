import numpy as np
import pytest

from app.prediction import predict_batch


class DummyModel:
    pass


class DummyPipeline:
    named_steps = {"model": DummyModel()}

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
