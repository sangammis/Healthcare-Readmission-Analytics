import numpy as np
import pandas as pd

from src.model_benchmark import build_models, calculate_metrics, choose_threshold


def test_benchmark_contains_eleven_distinct_models():
    models = build_models(pd.Series([0, 0, 0, 1, 1]))
    assert len(models) == 11
    assert len(set(models)) == 11
    # MLPClassifier's internal validation split is row-based, not patient-grouped.
    assert models["MLP Neural Network"].early_stopping is False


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


def test_passive_aggressive_classifier_is_trainable():
    from sklearn.linear_model import SGDClassifier

    model = build_models(pd.Series([0, 0, 1, 1]))["Passive Aggressive"]
    assert isinstance(model, SGDClassifier)
    assert model.loss == "hinge"
    assert model.learning_rate == "pa1"
    model.fit(np.array([[0.0], [1.0], [2.0], [3.0]]), np.array([0, 0, 1, 1]))
    assert model.n_iter_ > 0


def test_full_benchmark_pipeline_on_small_synthetic_dataset(tmp_path, monkeypatch):
    from src.model_benchmark import run_benchmark
    import joblib

    rng = np.random.default_rng(42)
    rows = 180
    labels = np.array(["<30", "NO"] * (rows // 2))
    rng.shuffle(labels)
    frame = pd.DataFrame({
        "encounter_id": np.arange(1, rows + 1),
        "patient_nbr": np.arange(1001, 1001 + rows),
        "readmitted": labels,
        "time_in_hospital": rng.integers(1, 15, size=rows),
        "num_medications": rng.integers(1, 25, size=rows),
        "age": rng.choice(["[40-50)", "[50-60)", "[60-70)"], size=rows),
        "gender": rng.choice(["Male", "Female"], size=rows),
    })
    source = tmp_path / "synthetic.csv"
    report_path = tmp_path / "benchmark.json"
    model_path = tmp_path / "best_model.joblib"
    frame.to_csv(source, index=False)
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)

    report = run_benchmark(source, report_path, model_path)
    artifact = joblib.load(model_path)

    from app.prediction import predict_batch
    monkeypatch.setattr("app.prediction._load_model_artifact", lambda: artifact)
    sample_features = frame.loc[0, artifact["feature_columns"]].to_dict()
    prediction = predict_batch([sample_features])

    assert len(report["models"]) == 11
    assert report["selected_model"] in report["models"]
    assert "pr_auc_average_precision" in report["selected_model_test_metrics"]
    assert report_path.is_file()
    assert artifact["feature_columns"]
    assert "patient_nbr" not in artifact["feature_columns"]
    assert "encounter_id" not in artifact["feature_columns"]
    assert "readmitted" not in artifact["feature_columns"]
    assert len(prediction["predictions"]) == 1
    assert prediction["predictions"][0]["early_readmission_class"] in (0, 1)
