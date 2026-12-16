"""Optional batch inference using the validated, versioned model artifact."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.config import get_settings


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
        raise ValueError("Model artifact is missing its feature contract or threshold")
    if not artifact["feature_columns"]:
        raise ValueError("Model artifact contains an empty feature contract")
    return artifact


def predict_batch(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Score up to 500 encounter feature rows without accepting identifiers."""
    if not records or len(records) > 500:
        raise ValueError("Submit between 1 and 500 encounter rows per request")
    artifact = _load_model_artifact()
    feature_columns = artifact["feature_columns"]
    frame = pd.DataFrame.from_records(records).replace({None: np.nan})
    missing = sorted(set(feature_columns) - set(frame.columns))
    if missing:
        raise ValueError(
            "Input is missing required model features: " + ", ".join(missing)
        )

    # Select only approved model inputs; IDs, target labels and extra columns
    # supplied by the caller are never passed to the estimator.
    model_input = frame.loc[:, feature_columns]
    numeric_values = model_input.select_dtypes(include=["number"])
    if not numeric_values.empty and not np.isfinite(
        numeric_values.to_numpy(dtype=float, na_value=np.nan)
    ).all():
        raise ValueError("Numeric model features must not contain infinite values")
    pipeline = artifact["pipeline"]
    estimator = pipeline.named_steps["model"]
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
        "threshold": threshold,
        "score_type": score_type,
        "predictions": rows,
        "warning": (
            "Retrospective research output using the dataset-defined "
            "early-readmission label. This is not a verified 30-day risk, "
            "clinical assessment or treatment recommendation."
        ),
    }
