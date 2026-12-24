"""HTTP prediction contracts using fitted local estimators and a stub caller."""
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBClassifier

from app import prediction
from src.model_benchmark import build_models


@pytest.fixture
def client(monkeypatch):
    from app import main

    monkeypatch.setattr(main, "settings", SimpleNamespace(prediction_enabled=True, environment="test"))
    route = next(r for r in main.app.routes if getattr(r, "path", "") == "/api/v1/predict/batch")
    dependency = route.dependant.dependencies[0].call
    main.app.dependency_overrides[dependency] = lambda: {"username": "test", "role": "analyst"}
    try:
        with TestClient(main.app, raise_server_exceptions=False) as test_client:
            yield test_client
    finally:
        main.app.dependency_overrides.pop(dependency, None)


@pytest.fixture
def artifact(monkeypatch):
    frame = pd.DataFrame({"count": [0, 1, 2, 3, 4, 5], "group": ["A", "B"] * 3})
    prep = ColumnTransformer([
        ("numeric", SimpleImputer(strategy="median"), ["count"]),
        ("categorical", OneHotEncoder(handle_unknown="ignore"), ["group"]),
    ])
    model = XGBClassifier(n_estimators=3, max_depth=2, n_jobs=2, objective="binary:logistic")
    pipeline = Pipeline([("preprocessor", prep), ("model", model)])
    pipeline.fit(frame, [0, 0, 0, 1, 1, 1])
    result = {"pipeline": pipeline, "feature_columns": ["count", "group"],
              "model_name": "XGBoost", "threshold": 0.5}
    monkeypatch.setattr(prediction, "_load_model_artifact", lambda: result)
    return result


def test_prediction_http_serializes_and_explains(client, artifact):
    response = client.post("/api/v1/predict/batch", json={
        "records": [{"count": None, "group": "A"}, {"count": "4", "group": "B"}],
        "explain_row": 1,
    })
    assert response.status_code == 200
    body = response.json()
    assert len(body["predictions"]) == 2
    assert isinstance(body["predictions"][0]["model_score"], float)
    assert body["explanation_capability"]["available"]
    assert body["explanation"]["row_index"] == 1
    assert body["explanation"]["contributions"]


@pytest.mark.parametrize("records", [
    [], [{"count": 1}], [{"count": "invalid", "group": "A"}],
    [{"count": 1, "group": "A"}, {"count": 2}],
    [{"group": "A"}, {"count": 2, "group": "B"}],
    [{"count": [], "group": "A"}],
])
def test_invalid_http_records(client, artifact, records):
    assert client.post("/api/v1/predict/batch", json={"records": records}).status_code == 422


def test_unsupported_estimator_still_predicts(client, artifact):
    pipeline = artifact["pipeline"]
    pipeline.steps[-1] = ("model", LogisticRegression().fit([[0, 0, 1], [1, 1, 0]], [0, 1]))
    response = client.post("/api/v1/predict/batch", json={
        "records": [{"count": 1, "group": "A"}], "explain_row": 0,
    })
    assert response.status_code == 200
    assert not response.json()["explanation_capability"]["available"]
    assert "LogisticRegression" in response.json()["explanation"]["reason"]


def test_missing_artifact_and_unexpected_failure(client, monkeypatch):
    def fail_missing():
        raise FileNotFoundError()
    monkeypatch.setattr(prediction, "_load_model_artifact", fail_missing)
    payload = {"records": [{"count": 1, "group": "A"}]}
    assert client.post("/api/v1/predict/batch", json=payload).status_code == 503
    def fail_unexpected():
        raise ValueError("internal failure")
    monkeypatch.setattr(prediction, "_load_model_artifact", fail_unexpected)
    response = client.post("/api/v1/predict/batch", json=payload)
    assert response.status_code == 500
    assert response.json()["detail"] == "Prediction could not be completed."


def test_benchmark_estimator_capabilities():
    models = build_models(pd.Series([0, 0, 1, 1]))
    for name, model in models.items():
        capability = prediction.explanation_capability({
            "pipeline": SimpleNamespace(named_steps={"model": model})
        })
        assert capability["available"] is (name == "XGBoost")
        if name != "XGBoost":
            assert capability["reason"]
