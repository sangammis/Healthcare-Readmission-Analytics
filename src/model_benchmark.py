"""Patient-grouped benchmark of 11 classifiers with imbalance-aware metrics."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression, SGDClassifier, PassiveAggressiveClassifier, RidgeClassifier
from sklearn.svm import LinearSVC
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier, ExtraTreesClassifier, AdaBoostClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.metrics import (
    accuracy_score, balanced_accuracy_score, precision_score, recall_score,
    f1_score, roc_auc_score, average_precision_score, brier_score_loss,
    confusion_matrix, precision_recall_curve,
)
from xgboost import XGBClassifier
from src.data_foundation import build_target, grouped_train_validation_test_split, build_preprocessor

def build_models(y_train: pd.Series) -> dict:
    positives = max(int(y_train.sum()), 1)
    negatives = max(int((y_train == 0).sum()), 1)
    return {
        "Logistic Regression": LogisticRegression(max_iter=1200, class_weight="balanced", n_jobs=-1),
        "Decision Tree": DecisionTreeClassifier(class_weight="balanced", min_samples_leaf=20, random_state=42),
        "Random Forest": RandomForestClassifier(n_estimators=160, class_weight="balanced_subsample", n_jobs=-1, random_state=42, min_samples_leaf=5),
        "Extra Trees": ExtraTreesClassifier(n_estimators=160, class_weight="balanced", n_jobs=-1, random_state=42, min_samples_leaf=5),
        "AdaBoost": AdaBoostClassifier(n_estimators=100, learning_rate=0.5, random_state=42),
        "SGD Logistic": SGDClassifier(loss="log_loss", class_weight="balanced", max_iter=1500, tol=1e-3, random_state=42),
        "Passive Aggressive": PassiveAggressiveClassifier(class_weight="balanced", max_iter=1500, tol=1e-3, random_state=42),
        "Linear SVM": LinearSVC(class_weight="balanced", max_iter=5000, random_state=42),
        "Ridge Classifier": RidgeClassifier(class_weight="balanced"),
        "MLP Neural Network": MLPClassifier(hidden_layer_sizes=(64, 32), max_iter=60, early_stopping=True, random_state=42),
        "XGBoost": XGBClassifier(
            n_estimators=220, max_depth=4, learning_rate=0.05, subsample=0.8,
            colsample_bytree=0.8, reg_lambda=2, eval_metric="logloss",
            scale_pos_weight=negatives / positives, tree_method="hist",
            n_jobs=-1, random_state=42,
        ),
    }

def _scores(model, X):
    if hasattr(model, "predict_proba"):
        return model.predict_proba(X)[:, 1], True
    return model.decision_function(X), False

def choose_threshold(y_true, scores) -> float:
    precision, recall, thresholds = precision_recall_curve(y_true, scores)
    if len(thresholds) == 0:
        return 0.5
    f1 = (2 * precision[:-1] * recall[:-1]) / np.maximum(precision[:-1] + recall[:-1], 1e-12)
    return float(thresholds[int(np.nanargmax(f1))])

def calculate_metrics(y_true, scores, threshold: float, probabilities: bool) -> dict:
    predictions = (scores >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, predictions, labels=[0, 1]).ravel()
    result = {
        "threshold": float(threshold),
        "accuracy": float(accuracy_score(y_true, predictions)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, predictions)),
        "precision": float(precision_score(y_true, predictions, zero_division=0)),
        "recall": float(recall_score(y_true, predictions, zero_division=0)),
        "f1": float(f1_score(y_true, predictions, zero_division=0)),
        "specificity": float(tn / (tn + fp)) if tn + fp else 0.0,
        "roc_auc": float(roc_auc_score(y_true, scores)) if len(np.unique(y_true)) == 2 else None,
        "pr_auc_average_precision": float(average_precision_score(y_true, scores)),
        "true_positive": int(tp), "false_positive": int(fp),
        "true_negative": int(tn), "false_negative": int(fn),
    }
    result["brier_score"] = float(brier_score_loss(y_true, scores)) if probabilities else None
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

def run_benchmark(input_path: str | Path, output_path: str | Path) -> dict:
    raw = pd.read_csv(input_path, low_memory=False)
    labelled, target_summary = build_target(raw)
    partitions = grouped_train_validation_test_split(labelled)
    train, validation, test = partitions["train"], partitions["validation"], partitions["test"]
    y_train = train["target_early_readmission"].astype(int)
    y_validation = validation["target_early_readmission"].astype(int)
    y_test = test["target_early_readmission"].astype(int)
    X_train = train.drop(columns=["target_early_readmission"])
    X_validation = validation.drop(columns=["target_early_readmission"])
    X_test = test.drop(columns=["target_early_readmission"])
    results = {}
    for name, estimator in build_models(y_train).items():
        pipeline = Pipeline([
            ("preprocessor", build_preprocessor(train)),
            ("model", clone(estimator)),
        ])
        pipeline.fit(X_train, y_train)
        validation_scores, validation_probabilities = _scores(pipeline, X_validation)
        threshold = choose_threshold(y_validation, validation_scores)
        test_scores, test_probabilities = _scores(pipeline, X_test)
        results[name] = {
            "validation_threshold": threshold,
            "test_metrics": calculate_metrics(y_test, test_scores, threshold, test_probabilities),
        }
    report = {
        "target": "dataset-defined early-readmission outcome; not independently verified 30-day outcome",
        "prediction_timing": "At discharge",
        "target_mapping": {"<30": 1, ">30": 0, "NO": 0, "missing_or_unknown": "excluded"},
        "target_summary": target_summary,
        "patient_grouped_partitions": _partition_summary(partitions),
        "validation_strategy": "GroupShuffleSplit by patient_nbr; no patient overlap; no temporal split available",
        "models": results,
        "selection_warning": "Thresholds are tuned on validation data; final performance is measured on held-out test data. This is retrospective research, not clinical validation.",
    }
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    tracking_uri = os.getenv("MLFLOW_TRACKING_URI")
    if tracking_uri:
        import mlflow
        mlflow.set_tracking_uri(tracking_uri)
        mlflow.set_experiment("healthcare-readmission-benchmark")
        with mlflow.start_run(run_name="11-model-grouped-benchmark"):
            mlflow.log_param("prediction_timing", "discharge")
            mlflow.log_param("validation_strategy", "patient_grouped")
            mlflow.log_param("models_benchmarked", len(results))
            mlflow.log_artifact(str(destination))
    return report

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/raw/diabetes_130_raw.csv")
    parser.add_argument("--output", default="reports/model_benchmark.json")
    args = parser.parse_args()
    result = run_benchmark(args.input, args.output)
    print(json.dumps({"models": len(result["models"]), "output": args.output}, indent=2))
