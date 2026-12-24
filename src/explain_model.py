"""Generate post-hoc SHAP feature-attribution summaries for the selected model."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import joblib
import numpy as np
import pandas as pd
import shap

from src.data_foundation import build_target


def explain_model(
    model_path: str | Path,
    input_path: str | Path,
    output_path: str | Path,
    sample_size: int = 30,
    background_size: int = 20,
) -> dict:
    artifact = joblib.load(model_path)
    pipeline = artifact["pipeline"]
    estimator = pipeline.named_steps["model"]
    preprocessor = pipeline.named_steps["preprocessor"]

    raw = pd.read_csv(input_path, low_memory=False)
    labelled, _ = build_target(raw)
    features = labelled.drop(columns=["target_early_readmission"])
    if features.empty:
        raise ValueError("No labelled rows are available for explanation")

    sample = features.sample(
        n=min(sample_size, len(features)),
        random_state=42,
    )
    background = features.sample(
        n=min(background_size, len(features)),
        random_state=21,
    )
    # Convert pandas nullable values (pd.NA) to NumPy-compatible NaN.
    sample = sample.astype(object).where(pd.notna(sample), np.nan)
    background = background.astype(object).where(pd.notna(background), np.nan)
    sample_matrix = preprocessor.transform(sample)
    background_matrix = preprocessor.transform(background)
    feature_names = list(preprocessor.get_feature_names_out())

    if hasattr(estimator, "feature_importances_"):
        explainer = shap.TreeExplainer(estimator)
        values = explainer.shap_values(sample_matrix)
        method = "TreeExplainer"
    elif hasattr(estimator, "coef_"):
        explainer = shap.LinearExplainer(estimator, background_matrix)
        values = explainer.shap_values(sample_matrix)
        method = "LinearExplainer"
    else:
        # Permutation SHAP is slower; keep the evaluation sample deliberately small.
        explainer = shap.Explainer(
            estimator.predict,
            background_matrix,
            algorithm="permutation",
        )
        explanation = explainer(
            sample_matrix,
            max_evals=2 * sample_matrix.shape[1] + 1,
        )
        values = explanation.values
        method = "PermutationExplainer"

    if isinstance(values, list):
        values = values[1] if len(values) > 1 else values[0]
    values = np.asarray(values)
    if values.ndim == 3:
        values = values[:, :, -1]
    if values.ndim != 2 or values.shape[1] != len(feature_names):
        raise ValueError(
            "SHAP output shape did not match transformed model feature names"
        )

    importance = np.abs(values).mean(axis=0)
    ranked = sorted(
        [
            {"feature": name, "mean_absolute_shap": float(score)}
            for name, score in zip(feature_names, importance)
        ],
        key=lambda item: item["mean_absolute_shap"],
        reverse=True,
    )
    report = {
        "model_name": artifact.get("model_name"),
        "threshold": artifact.get("threshold"),
        "explainer": method,
        "rows_explained": int(len(sample)),
        "transformed_feature_count": len(feature_names),
        "top_features": ranked[:30],
        "interpretation_warning": (
            "SHAP values describe this fitted model's associations on a "
            "retrospective dataset. They do not establish causality or clinical "
            "importance and are not treatment recommendations."
        ),
    }
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="reports/best_readmission_model.joblib")
    parser.add_argument("--input", default="data/raw/diabetes_130_raw.csv")
    parser.add_argument("--output", default="reports/shap_summary.json")
    parser.add_argument("--sample-size", type=int, default=30)
    parser.add_argument("--background-size", type=int, default=20)
    args = parser.parse_args()
    result = explain_model(
        args.model,
        args.input,
        args.output,
        args.sample_size,
        args.background_size,
    )
    print(json.dumps({
        "model_name": result["model_name"],
        "explainer": result["explainer"],
        "top_features": result["top_features"][:10],
        "output": args.output,
    }, indent=2))
