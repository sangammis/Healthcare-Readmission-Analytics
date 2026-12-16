import numpy as np
import pandas as pd

from src.model_benchmark import build_models, calculate_metrics, choose_threshold


def test_benchmark_contains_eleven_distinct_models():
    models = build_models(pd.Series([0, 0, 0, 1, 1]))
    assert len(models) == 11
    assert len(set(models)) == 11


def test_threshold_is_selected_from_validation_scores():
    y = np.array([0, 0, 0, 1, 1, 1])
    scores = np.array([0.1, 0.2, 0.3, 0.6, 0.7, 0.8])
    threshold = choose_threshold(y, scores)
    assert 0.3 <= threshold <= 0.8


def test_metrics_include_imbalance_aware_measures_and_confusion_counts():
    y = np.array([0, 0, 0, 0, 1, 1])
    scores = np.array([0.1, 0.2, 0.3, 0.4, 0.8, 0.9])
    metrics = calculate_metrics(y, scores, 0.5, probabilities=True)
    assert metrics["recall"] == 1.0
    assert metrics["specificity"] == 1.0
    assert metrics["pr_auc_average_precision"] == 1.0
    assert metrics["true_positive"] == 2
    assert metrics["false_negative"] == 0
    assert metrics["brier_score"] is not None


def test_passive_aggressive_sgd_replacement_is_trainable():
    model = build_models(pd.Series([0, 0, 1, 1]))["Passive Aggressive"]
    model.fit(np.array([[0.0], [1.0], [2.0], [3.0]]), np.array([0, 0, 1, 1]))
    assert model.learning_rate == "pa1"
