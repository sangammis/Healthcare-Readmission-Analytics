# Model benchmarking and evaluation

Run the grouped benchmark after validating the source CSV:

    python src/model_benchmark.py --input data/raw/diabetes_130_raw.csv --output reports/model_benchmark.json

The benchmark evaluates 11 models: Logistic Regression, Decision Tree, Random
Forest, Extra Trees, AdaBoost, SGD Logistic, Passive Aggressive, Linear SVM,
Ridge Classifier, MLP Neural Network and XGBoost.

It uses the shared Phase 1 target mapping and patient-grouped
train/validation/test partitions. Preprocessing is fitted within each training
pipeline. Both patient and encounter identifiers and the target are excluded
from predictors. The validation partition selects an F1-oriented threshold;
the held-out test partition reports accuracy, balanced accuracy, precision,
recall, F1, specificity, ROC-AUC, PR-AUC/average precision, confusion-matrix
counts and Brier score where probability outputs are available.

Class imbalance is handled through class weights for supported estimators and
scale_pos_weight for XGBoost. Some estimators do not produce calibrated
probabilities; their decision scores are used for ranking and threshold
selection, and Brier score is omitted. Threshold selection is a research
trade-off, not a clinical operating threshold.

Set MLFLOW_TRACKING_URI to log the benchmark report as an MLflow artifact.
MLflow is an optional dependency and should be installed in the experiment
environment, not necessarily in the lean application containers.

The dataset has no encounter timestamp for a true temporal split and its label
does not independently prove a 30-day outcome. Do not claim temporal
generalization, calibration quality, clinical validity or patient outcome
improvement from these experiments.
