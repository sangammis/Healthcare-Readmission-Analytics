"""Optional batch inference using the validated, versioned model artifact."""
from __future__ import annotations

from functools import lru_cache
from math import isfinite
from numbers import Integral, Real
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.config import get_settings
from src.data_foundation import TRAINING_CSV_NA_VALUES, normalize_feature_value


class PredictionInputError(ValueError):
    """A submitted record does not match the model input contract."""


def _normalize_categorical_input(frame: pd.DataFrame, preprocessor) -> pd.DataFrame:
    """Match the fitted encoder's categorical representation per feature."""
    frame = frame.copy()
    for name, transformer, columns in preprocessor.transformers_:
        if name != "categorical":
            continue
        encoder = (
            transformer.named_steps.get("onehot")
            if hasattr(transformer, "named_steps") else transformer
        )
        categories = getattr(encoder, "categories_", None)
        if categories is None:
            continue
        for column, vocabulary in zip(columns, categories):
            known = set(vocabulary)
            if not all(isinstance(value, str) for value in known):
                continue

            def normalize_category(value):
                if isinstance(value, str):
                    # Raw CSV tokens have already been handled before trimming.
                    return value
                if isinstance(value, Integral) and not isinstance(value, (bool, np.bool_)):
                    return str(int(value))
                if isinstance(value, Real) and not pd.isna(value):
                    if not isinstance(value, (bool, np.bool_)) and isfinite(value):
                        integer = int(value)
                        if value == integer and str(integer) in known:
                            return str(integer)
                    return str(value)
                return value

            frame[column] = frame[column].map(normalize_category)
    return frame


@lru_cache(maxsize=1)
def _load_model_artifact():
    settings = get_settings()
    path = Path(settings.model_artifact_path)
    if not path.is_file():
        raise FileNotFoundError(
            f"Model artifact not found at {path}. Run the model benchmark first "
            "and mount reports/best_readmission_model.joblib into the API container."
        )
    try:
        import joblib
        artifact = joblib.load(path)
    except ImportError as exc:
        raise RuntimeError(
            "Model serving dependencies are not installed. Build the API image "
            "with INSTALL_MODEL_SERVING=true."
        ) from exc
    required = {"pipeline", "model_name", "threshold", "feature_columns"}
    if not required.issubset(artifact):
        raise RuntimeError("Model artifact is missing its feature contract or threshold")
    if not artifact["feature_columns"]:
        raise RuntimeError("Model artifact contains an empty feature contract")
    return artifact


def _prepare_model_input(records: list[dict[str, Any]]):
    if not records or len(records) > 500:
        raise PredictionInputError("Submit between 1 and 500 encounter rows per request")
    artifact = _load_model_artifact()
    feature_columns = artifact["feature_columns"]
    required_features = set(feature_columns)
    # Preserve original scalar types before pandas can coerce integers with nulls
    # into floating point values in categorical columns.
    frame = pd.DataFrame(records, dtype=object)
    frame = frame.astype(object).where(pd.notna(frame), np.nan)
    missing = sorted(required_features - set(frame.columns))
    if missing:
        raise PredictionInputError(
            "Input is missing required model features: " + ", ".join(missing)
        )
    for index, record in enumerate(records):
        missing = sorted(required_features - set(record))
        if missing:
            raise PredictionInputError(
                f"Input record {index} is missing required model features: "
                + ", ".join(missing)
            )
        for feature in feature_columns:
            if not pd.api.types.is_scalar(record[feature]):
                raise PredictionInputError(f"Input record {index} contains a non-scalar model feature")

    # Select only approved model inputs; IDs, target labels and extra columns
    # supplied by the caller are never passed to the estimator.
    model_input = frame.loc[:, feature_columns].apply(
        lambda column: pd.Series(
            [normalize_feature_value(value) for value in column],
            index=column.index, dtype=object,
        )
    )
    preprocessor = artifact["pipeline"].named_steps["preprocessor"]
    model_input = _normalize_categorical_input(model_input, preprocessor)
    numeric_columns = None

    for name, _, columns in preprocessor.transformers_:
        if name == "numeric":
            numeric_columns = list(columns)
            break

    if numeric_columns is None:
        raise RuntimeError(
            "Model artifact is missing its numeric preprocessing transformer"
        )

    numeric_values = model_input.loc[:, numeric_columns].apply(
        pd.to_numeric, errors="coerce"
    )

    original_numeric_values = model_input.loc[:, numeric_columns]

    invalid_values = original_numeric_values.notna() & numeric_values.isna()

    if invalid_values.any().any():
        raise PredictionInputError("Numeric model features contain invalid values")

    # Convert valid numeric strings and preserve missing values for the imputer.
    model_input = model_input.copy()
    model_input.loc[:, numeric_columns] = numeric_values

    # Allow NaN values, but reject positive and negative infinity.
    finite_values = numeric_values.to_numpy(dtype=float)
    if not np.isfinite(finite_values[~np.isnan(finite_values)]).all():
        raise PredictionInputError("Numeric model features must not contain infinite values")
    return artifact, model_input


def predict_batch(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Score up to 500 encounter feature rows without accepting identifiers."""
    artifact, model_input = _prepare_model_input(records)
    pipeline = artifact["pipeline"]
    if hasattr(pipeline, "predict_proba"):
        scores = pipeline.predict_proba(model_input)[:, 1]
        score_type = "uncalibrated_probability"
    else:
        scores = pipeline.decision_function(model_input)
        score_type = "decision_function_score"

    threshold = float(artifact["threshold"])
    predictions = (scores >= threshold).astype(int)
    rows = [
        {
            "row_index": index,
            "early_readmission_class": int(prediction),
            "model_score": float(score),
            "score_type": score_type,
        }
        for index, (prediction, score) in enumerate(zip(predictions, scores))
    ]
    return {
        "model_name": artifact["model_name"],
        "explanation_capability": explanation_capability(artifact),
        "threshold": threshold,
        "score_type": score_type,
        "predictions": rows,
        "warning": (
            "Retrospective research output using the dataset-defined "
            "early-readmission label. This is not a verified 30-day risk, "
            "clinical assessment or treatment recommendation."
        ),
    }


def explanation_capability(artifact: dict) -> dict[str, Any]:
    """Report support for the native XGBoost contribution implementation."""
    estimator = artifact["pipeline"].named_steps.get("model")
    if estimator is None:
        return {"available": False, "reason": "The model has no supported explanation estimator."}
    try:
        from xgboost import XGBClassifier
    except ImportError:
        return {"available": False, "reason": "XGBoost explanation support is not installed."}
    if not isinstance(estimator, XGBClassifier):
        return {
            "available": False,
            "reason": f"Per-record TreeSHAP is unavailable for {type(estimator).__name__}.",
        }
    if estimator.get_xgb_params().get("objective") != "binary:logistic":
        return {"available": False, "reason": "TreeSHAP requires binary logistic XGBoost."}
    return {"available": True, "reason": None}


def explain_prediction(record: dict[str, Any], top_k: int = 20) -> dict[str, Any]:
    """Return per-feature TreeSHAP contributions for one XGBoost prediction."""
    if not 1 <= top_k <= 100:
        raise PredictionInputError("top_k must be between 1 and 100")
    artifact, model_input = _prepare_model_input([record])
    pipeline = artifact["pipeline"]
    capability = explanation_capability(artifact)
    if not capability["available"]:
        return capability
    from xgboost import DMatrix

    estimator = pipeline.named_steps["model"]
    preprocessor = pipeline.named_steps["preprocessor"]
    matrix = preprocessor.transform(model_input)
    names = list(preprocessor.get_feature_names_out())
    booster = estimator.get_booster()
    contributions = booster.predict(
        DMatrix(matrix, feature_names=booster.feature_names, nthread=2),
        pred_contribs=True,
    )
    if contributions.shape != (1, len(names) + 1):
        raise RuntimeError("The model returned an unexpected explanation shape.")
    values = contributions[0]
    ranked = sorted(
        (
            {"feature": name, "contribution": float(value)}
            for name, value in zip(names, values[:-1])
        ),
        key=lambda item: abs(item["contribution"]),
        reverse=True,
    )
    return {
        "available": True,
        "reason": None,
        "model_name": artifact["model_name"],
        "output_scale": "log_odds",
        "base_value": float(values[-1]),
        "model_output": float(values.sum()),
        "contributions": ranked[:top_k],
        "other_contribution": sum(item["contribution"] for item in ranked[top_k:]),
        "warning": "Contributions describe model associations, not clinical causes.",
    }
