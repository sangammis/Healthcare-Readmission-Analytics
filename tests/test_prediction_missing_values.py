"""Prediction normalization follows the training missing-text rules."""
import numpy as np
import pandas as pd
import pytest
import csv
from copy import deepcopy
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from app import prediction
from src.data_foundation import (
    TRAINING_CSV_NA_VALUES, build_preprocessor, normalize_missing_values,
)


@pytest.fixture
def artifact(monkeypatch):
    # Fit only a small synthetic fixture, never the project model artifact.
    frame = pd.DataFrame({
        "count": [1, 2, 3, 4, 5, 6, 7, 8],
        "weight": ["low", "high", "?", "low"] * 2,
        "medical_specialty": ["A", "B", "?", "A"] * 2,
        "max_glu_serum": ["Norm", "None", "?", "Norm"] * 2,
        "A1Cresult": ["Norm", ">8", "?", "Norm"] * 2,
    })
    normalized = normalize_missing_values(frame)
    normalized = normalized.astype(object).where(pd.notna(normalized), np.nan)
    normalized["count"] = pd.to_numeric(normalized["count"])
    pipeline = Pipeline([
        ("preprocessor", build_preprocessor(frame)),
        ("model", LogisticRegression()),
    ])
    pipeline.fit(normalized, [0, 0, 1, 1, 0, 1, 1, 0])
    result = {"pipeline": pipeline, "feature_columns": list(frame.columns),
              "model_name": "synthetic", "threshold": 0.5}
    monkeypatch.setattr(prediction, "_load_model_artifact", lambda: result)
    return result


@pytest.mark.parametrize("missing", [None, "", "   ", "\t", "?", "  ?  "])
def test_missing_representations_have_identical_predictions(artifact, missing):
    fields = ["weight", "medical_specialty", "max_glu_serum", "A1Cresult"]
    reference = {"count": 3, **dict.fromkeys(fields, None)}
    record = {"count": 3, **dict.fromkeys(fields, missing)}
    _, prepared = prediction._prepare_model_input([record])
    assert prepared[fields].isna().all().all()
    expected = prediction.predict_batch([reference])["predictions"][0]
    actual = prediction.predict_batch([record])["predictions"][0]
    assert actual == expected


def test_valid_values_are_preserved_and_text_is_trimmed(artifact):
    record = {"count": 4, "weight": " low ", "medical_specialty": "A",
              "max_glu_serum": " None ", "A1Cresult": ">8"}
    _, prepared = prediction._prepare_model_input([record])
    assert prepared.loc[0, "count"] == 4
    assert prepared.loc[0, "weight"] == "low"
    assert prepared.loc[0, "medical_specialty"] == "A"
    assert prepared.loc[0, "max_glu_serum"] == "None"
    assert prepared.loc[0, "A1Cresult"] == ">8"


def test_none_policy_follows_raw_csv_parser_even_when_learned(artifact):
    record = {"count": 4, "weight": "None", "medical_specialty": "A",
              "max_glu_serum": "None", "A1Cresult": ">8"}
    _, prepared = prediction._prepare_model_input([record])
    assert pd.isna(prepared.loc[0, "weight"])
    assert pd.isna(prepared.loc[0, "max_glu_serum"])


@pytest.mark.parametrize("token", sorted(TRAINING_CSV_NA_VALUES - {""}))
def test_csv_token_recognition_precedes_stripping(artifact, token):
    stream = StringIO()
    writer = csv.writer(stream)
    writer.writerows([["weight", "count"], [token, 1], [f" {token} ", 2]])
    stream.seek(0)
    training = normalize_missing_values(pd.read_csv(stream))
    base = {"count": 1, "weight": token, "medical_specialty": "A",
            "max_glu_serum": "Norm", "A1Cresult": ">8"}
    _, prepared = prediction._prepare_model_input(
        [base, dict(base, weight=f" {token} ")]
    )
    assert pd.isna(training.loc[0, "weight"])
    assert pd.isna(prepared.loc[0, "weight"])
    assert training.loc[1, "weight"] == prepared.loc[1, "weight"] == token


def test_large_categorical_integer_is_exact_and_inputs_unchanged(artifact):
    huge = 2**128 + 123
    records = [{"count": 4, "weight": huge, "medical_specialty": "A",
                "max_glu_serum": "Norm", "A1Cresult": ">8"}]
    original = deepcopy(records)
    _, prepared = prediction._prepare_model_input(records)
    assert prepared.loc[0, "weight"] == str(huge)
    assert prepared.loc[0, "count"] == 4
    prediction.predict_batch(records)
    assert records == original


def test_training_csv_na_tokens_match_parser_defaults(artifact):
    for token in TRAINING_CSV_NA_VALUES - {""}:
        parsed = pd.read_csv(StringIO(f"value,other\n{token},1\n"))
        assert pd.isna(parsed.loc[0, "value"])
    record = {"count": "NA", "weight": "NA", "medical_specialty": "A",
              "max_glu_serum": "Norm", "A1Cresult": ">8"}
    _, prepared = prediction._prepare_model_input([record])
    assert pd.isna(prepared.loc[0, "count"])
    assert pd.isna(prepared.loc[0, "weight"])


@pytest.fixture
def existing_artifact(monkeypatch):
    import joblib

    path = Path(__file__).resolve().parents[1] / "reports/best_readmission_model.joblib"
    if not path.is_file():
        pytest.skip("Local trained artifact is not present")
    result = joblib.load(path)
    monkeypatch.setattr(prediction, "_load_model_artifact", lambda: result)
    prep = result["pipeline"].named_steps["preprocessor"]
    record = {}
    for name, transformer, columns in prep.transformers_:
        if name == "numeric":
            record.update(dict.fromkeys(columns, 1))
        elif name == "categorical":
            for column, categories in zip(columns, transformer.named_steps["onehot"].categories_):
                record[column] = str(categories[0])
    return result, prep, record


def test_existing_encoder_numeric_codes_and_null_batch(existing_artifact):
    _, prep, record = existing_artifact
    numeric = dict(record, diag_1=250)
    string = dict(record, diag_1="250")
    floating = dict(record, diag_1=250.0)
    null = dict(record, diag_1=None)
    _, prepared = prediction._prepare_model_input([numeric, null, floating])
    _, reference = prediction._prepare_model_input([string, null, string])
    pd.testing.assert_frame_equal(prepared, reference)
    actual_matrix = prep.transform(prepared)
    expected_matrix = prep.transform(reference)
    if hasattr(actual_matrix, "toarray"):
        actual_matrix = actual_matrix.toarray()
        expected_matrix = expected_matrix.toarray()
    np.testing.assert_allclose(actual_matrix, expected_matrix)
    assert prediction.predict_batch([numeric, null, floating]) == prediction.predict_batch(
        [string, null, string]
    )
    if prediction.explanation_capability(existing_artifact[0])["available"]:
        assert prediction.explain_prediction(numeric) == prediction.explain_prediction(string)
        assert prediction.explain_prediction(floating) == prediction.explain_prediction(string)


def test_existing_encoder_csv_and_json_none(existing_artifact):
    _, _, record = existing_artifact
    csv = pd.read_csv(StringIO("max_glu_serum\nNone\nNorm\n"))
    csv_value = csv.iloc[0, 0]
    csv_record = dict(record, max_glu_serum=None if pd.isna(csv_value) else csv_value)
    json_record = dict(record, max_glu_serum="None")
    _, csv_input = prediction._prepare_model_input([csv_record])
    _, json_input = prediction._prepare_model_input([json_record])
    pd.testing.assert_frame_equal(csv_input, json_input)
    assert prediction.predict_batch([csv_record]) == prediction.predict_batch([json_record])


def test_existing_artifact_explains_selected_mixed_batch_row(existing_artifact, monkeypatch):
    result, _, record = existing_artifact
    if not prediction.explanation_capability(result)["available"]:
        pytest.skip("Local artifact does not support TreeSHAP")
    from app import main

    monkeypatch.setattr(main, "settings", SimpleNamespace(prediction_enabled=True))
    rows = [
        dict(record, diag_1=None, max_glu_serum="None"),
        dict(record, diag_1=250.0, max_glu_serum=" None "),
        dict(record, diag_1=250, max_glu_serum=" None "),
    ]
    equivalent = dict(record, diag_1="250", max_glu_serum="\tNone ")
    original = deepcopy(rows)
    response = main.predict_readmission_batch(
        main.BatchPredictionRequest(records=rows, explain_row=1),
        {"username": "test"},
    )
    expected = prediction.explain_prediction(equivalent)
    assert response["explanation"] == dict(expected, row_index=1)
    assert response["predictions"][1]["model_score"] == response["predictions"][2]["model_score"]
    assert rows == original
