"""Patient-grouped benchmark with validation-only model selection and held-out test."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.ensemble import (
    AdaBoostClassifier,
    ExtraTreesClassifier,
    RandomForestClassifier,
)
from sklearn.linear_model import (
    LogisticRegression,
    RidgeClassifier,
    SGDClassifier,
)
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier

from src.data_foundation import (
    build_preprocessor,
    build_target,
    grouped_train_validation_test_split,
)


def build_models(y_train: pd.Series) -> dict:
    positives = max(int(y_train.sum()), 1)
    negatives = max(int((y_train == 0).sum()), 1)
    return {
        "Logistic Regression": LogisticRegression(
            max_iter=1200, class_weight="balanced"
        ),
        "Decision Tree": DecisionTreeClassifier(
            class_weight="balanced", min_samples_leaf=20, random_state=42
        ),
        "Random Forest": RandomForestClassifier(
            n_estimators=160, class_weight="balanced_subsample", n_jobs=2,
            random_state=42, min_samples_leaf=5,
        ),
        "Extra Trees": ExtraTreesClassifier(
            n_estimators=160, class_weight="balanced", n_jobs=2,
            random_state=42, min_samples_leaf=5,
        ),
        "AdaBoost": AdaBoostClassifier(
            n_estimators=100, learning_rate=0.5, random_state=42
        ),
        "SGD Logistic": SGDClassifier(
            loss="log_loss", class_weight="balanced", max_iter=1500,
            tol=1e-3, random_state=42,
        ),
        "Passive Aggressive": SGDClassifier(
            loss="hinge", penalty=None, learning_rate="pa1", eta0=1.0,
            class_weight="balanced",
            max_iter=1500,
            tol=1e-3,
            random_state=42,
        ),
        "Linear SVM": LinearSVC(
            class_weight="balanced", max_iter=5000, random_state=42
        ),
        "Ridge Classifier": RidgeClassifier(class_weight="balanced"),
        "MLP Neural Network": MLPClassifier(
            hidden_layer_sizes=(64, 32), max_iter=60,
            # The internal early-stopping split is row-based and can place
            # encounters from one patient on both sides. Avoid that leakage.
            early_stopping=False, random_state=42,
        ),
        "XGBoost": XGBClassifier(
            n_estimators=220, max_depth=4, learning_rate=0.05,
            subsample=0.8, colsample_bytree=0.8, reg_lambda=2,
            eval_metric="logloss", scale_pos_weight=negatives / positives,
            tree_method="hist", n_jobs=2, random_state=42,
        ),
    }


def _scores(model, X) -> tuple[np.ndarray, bool]:
    if hasattr(model, "predict_proba"):
        return np.asarray(model.predict_proba(X)[:, 1]), True
    return np.asarray(model.decision_function(X)), False


def choose_threshold(y_true, scores) -> float:
    """Choose an F1-oriented threshold using validation data only."""
    if len(np.unique(y_true)) != 2:
        raise ValueError("Threshold selection requires both classes in validation data")
    precision, recall, thresholds = precision_recall_curve(y_true, scores)
    if len(thresholds) == 0:
        return float(np.median(scores))
    f1 = (
        2 * precision[:-1] * recall[:-1]
        / np.maximum(precision[:-1] + recall[:-1], 1e-12)
    )
    return float(thresholds[int(np.nanargmax(f1))])


def calculate_metrics(
    y_true,
    scores,
    threshold: float,
    probabilities: bool,
) -> dict:
    if len(np.unique(y_true)) != 2:
        raise ValueError("Evaluation requires both classes in the evaluated partition")
    predictions = (scores >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(
        y_true, predictions, labels=[0, 1]
    ).ravel()
    result = {
        "threshold": float(threshold),
        "accuracy": float(accuracy_score(y_true, predictions)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, predictions)),
        "precision": float(precision_score(y_true, predictions, zero_division=0)),
        "recall": float(recall_score(y_true, predictions, zero_division=0)),
        "f1": float(f1_score(y_true, predictions, zero_division=0)),
        "specificity": float(tn / (tn + fp)) if tn + fp else 0.0,
        "roc_auc": float(roc_auc_score(y_true, scores)),
        "pr_auc_average_precision": float(average_precision_score(y_true, scores)),
        "true_positive": int(tp),
        "false_positive": int(fp),
        "true_negative": int(tn),
        "false_negative": int(fn),
    }
    result["brier_score"] = (
        float(brier_score_loss(y_true, scores)) if probabilities else None
    )
    return result


def _partition_summary(partitions: dict) -> dict:
    summary = {}
    for name, part in partitions.items():
        y = part["target_early_readmission"]
        summary[name] = {
            "rows": int(len(part)),
            "unique_patients": int(part["patient_nbr"].nunique()),
            "positive_count": int(y.sum()),
            "positive_prevalence": float(y.mean()),
        }
    return summary


def _subgroup_metrics(
    test_frame: pd.DataFrame,
    y_test: pd.Series,
    scores: np.ndarray,
    threshold: float,
    probabilities: bool,
    min_group_size: int = 30,
) -> dict:
    """Report descriptive subgroup performance; flag small groups explicitly."""
    report = {}
    for column in ("gender", "race", "age"):
        if column not in test_frame.columns:
            continue
        column_report = {}
        groups = test_frame[column].astype("string").fillna("Unknown")
        for value in sorted(groups.unique()):
            mask = groups.eq(value).to_numpy()
            count = int(mask.sum())
            group_y = y_test.to_numpy()[mask]
            entry = {
                "rows": count,
                "positive_prevalence": float(group_y.mean()) if count else None,
            }
            if count < min_group_size or len(np.unique(group_y)) != 2:
                entry["status"] = "insufficient_sample_or_single_class"
                entry["metrics"] = None
            else:
                entry["status"] = "descriptive_only"
                entry["metrics"] = calculate_metrics(
                    group_y, scores[mask], threshold, probabilities
                )
            column_report[str(value)] = entry
        report[column] = column_report
    return report


def run_benchmark(
    input_path: str | Path,
    output_path: str | Path,
    model_output_path: str | Path,
    *,
    track: bool = True,
) -> dict:
    serving = (PROJECT_ROOT / "reports/best_readmission_model.joblib").resolve()
    if serving in {Path(model_output_path).resolve(), Path(output_path).resolve()}:
        raise ValueError("Training cannot write the serving artifact; use a candidate path")
    if Path(model_output_path).resolve() == Path(output_path).resolve():
        raise ValueError("Model and report outputs must be different")
    raw = pd.read_csv(input_path, low_memory=False)
    labelled, target_summary = build_target(raw)
    if target_summary["positive_rows"] == 0 or target_summary["negative_rows"] == 0:
        raise ValueError("The labelled dataset must contain both target classes")

    partitions = grouped_train_validation_test_split(labelled)
    train = partitions["train"]
    validation = partitions["validation"]
    test = partitions["test"]

    for name, part in partitions.items():
        if part["target_early_readmission"].nunique() != 2:
            raise ValueError(
                f"The {name} partition contains only one target class. "
                "Change the grouped split seed or split proportions; do not "
                "fall back to encounter-level splitting."
            )

    y_train = train["target_early_readmission"].astype(int)
    y_validation = validation["target_early_readmission"].astype(int)
    y_test = test["target_early_readmission"].astype(int)
    X_train = train.drop(columns=["target_early_readmission"])
    X_validation = validation.drop(columns=["target_early_readmission"])
    X_test = test.drop(columns=["target_early_readmission"])
    # Convert pandas nullable string columns to object with np.nan
    # so scikit-learn imputers can handle missing values consistently.
    for frame in (X_train, X_validation, X_test):
        string_columns = frame.select_dtypes(include=["string"]).columns
        for column in string_columns:
            frame[column] = frame[column].astype(object).where(
                frame[column].notna(), np.nan
            )

    results = {}
    selected_name = None
    selected_pipeline = None
    selected_threshold = None
    best_validation_key = None

    # Retain only the current validation leader. Keeping all 11 fitted pipelines
    # in memory can exhaust RAM on a laptop and provides no benefit after each
    # candidate's validation metrics have been recorded.
    for name, estimator in build_models(y_train).items():
        pipeline = Pipeline([
            ("preprocessor", build_preprocessor(train)),
            ("model", clone(estimator)),
        ])
        pipeline.fit(X_train, y_train)
        validation_scores, validation_probabilities = _scores(
            pipeline, X_validation
        )
        threshold = choose_threshold(y_validation, validation_scores)
        validation_metrics = calculate_metrics(
            y_validation, validation_scores, threshold, validation_probabilities
        )
        results[name] = {
            "validation_threshold": threshold,
            "validation_metrics": validation_metrics,
        }
        validation_key = (
            validation_metrics["pr_auc_average_precision"],
            validation_metrics["f1"],
        )
        if best_validation_key is None or validation_key > best_validation_key:
            selected_name = name
            selected_pipeline = pipeline
            selected_threshold = threshold
            best_validation_key = validation_key
        del pipeline

    if selected_pipeline is None or selected_name is None or selected_threshold is None:
        raise RuntimeError("No model candidate completed validation successfully")

    # Model choice is made using validation PR-AUC, not the held-out test set.
    test_scores, test_probabilities = _scores(selected_pipeline, X_test)
    test_metrics = calculate_metrics(
        y_test, test_scores, selected_threshold, test_probabilities
    )
    subgroup_metrics = _subgroup_metrics(
        test, y_test, test_scores, selected_threshold, test_probabilities
    )

    model_path = Path(model_output_path)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    selected_preprocessor = selected_pipeline.named_steps["preprocessor"]
    required_feature_columns = []
    for transformer_name, _, columns in selected_preprocessor.transformers_:
        # ColumnTransformer records intentionally excluded columns under its
        # synthetic "remainder" entry when remainder="drop". Those are not
        # model inputs and must never enter the serving feature contract.
        if transformer_name == "remainder":
            continue
        if isinstance(columns, (list, tuple, np.ndarray)):
            required_feature_columns.extend(list(columns))

    forbidden_features = {
        "patient_nbr", "encounter_id", "readmitted", "target_early_readmission"
    }
    leaked_features = forbidden_features.intersection(required_feature_columns)
    if leaked_features:
        raise RuntimeError(
            "Model feature contract contains forbidden identifier/target columns: "
            + ", ".join(sorted(leaked_features))
        )

    joblib.dump(
        {
            "pipeline": selected_pipeline,
            "model_name": selected_name,
            "threshold": selected_threshold,
            "selection_metric": "validation_pr_auc_average_precision",
            "feature_columns": required_feature_columns,
        },
        model_path,
    )

    report = {
        "target": (
            "dataset-defined early-readmission outcome; not independently "
            "verified 30-day outcome"
        ),
        "prediction_timing": "At discharge",
        "target_mapping": {
            "<30": 1,
            ">30": 0,
            "NO": 0,
            "missing_or_unknown": "excluded",
        },
        "target_summary": target_summary,
        "patient_grouped_partitions": _partition_summary(partitions),
        "validation_strategy": (
            "GroupShuffleSplit by patient_nbr; no patient overlap; no temporal "
            "split available"
        ),
        "model_selection_metric": (
            "Validation PR-AUC (average precision), with validation F1 as tie-break"
        ),
        "models": results,
        "selected_model": selected_name,
        "selected_model_test_metrics": test_metrics,
        "selected_model_subgroup_metrics": subgroup_metrics,
        "model_artifact": str(model_path),
        "evaluation_warning": (
            "All 11 candidates are compared on validation data. The held-out "
            "test partition is evaluated only for the selected model. Threshold "
            "selection and model choice are research procedures, not clinical "
            "operating thresholds or clinical validation."
        ),
    }

    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")

    tracking_uri = os.getenv("MLFLOW_TRACKING_URI")
    if track and tracking_uri:
        import mlflow

        mlflow.set_tracking_uri(tracking_uri)
        mlflow.set_experiment("healthcare-readmission-benchmark")
        with mlflow.start_run(run_name="patient-grouped-11-model-benchmark"):
            mlflow.log_param("prediction_timing", "discharge")
            mlflow.log_param("validation_strategy", "patient_grouped")
            mlflow.log_param("model_selection_metric", "validation_pr_auc_average_precision")
            mlflow.log_param("selected_model", selected_name)
            for candidate_name, candidate_result in results.items():
                with mlflow.start_run(run_name=candidate_name, nested=True):
                    mlflow.log_param("candidate_model", candidate_name)
                    mlflow.log_param(
                        "validation_threshold",
                        candidate_result["validation_threshold"],
                    )
                    mlflow.log_metrics({
                        f"validation_{key}": value
                        for key, value in candidate_result["validation_metrics"].items()
                        if isinstance(value, (int, float)) and value is not None
                    })
            mlflow.log_metrics({
                f"selected_test_{key}": value
                for key, value in test_metrics.items()
                if isinstance(value, (int, float)) and value is not None
            })
            mlflow.log_artifact(str(destination))
            mlflow.log_artifact(str(model_path))

    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/raw/diabetes_130_raw.csv")
    parser.add_argument("--output", default="reports/model_benchmark.json")
    parser.add_argument(
        "--model-output",
        required=True,
    )
    args = parser.parse_args()
    result = run_benchmark(args.input, args.output, args.model_output)
    print(json.dumps({
        "models_benchmarked": len(result["models"]),
        "selected_model": result["selected_model"],
        "test_metrics": result["selected_model_test_metrics"],
        "report": args.output,
        "model_artifact": args.model_output,
    }, indent=2))
