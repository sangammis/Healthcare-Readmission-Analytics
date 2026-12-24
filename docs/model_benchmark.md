# Model benchmarking and evaluation

Run the patient-grouped benchmark after validating the source CSV:

```bash
python scripts/run_model_candidate.py \
  --input data/raw/diabetes_130_raw.csv \
  --output-root reports/model_candidates --run-id review_001
```

Candidate training never promotes the result. Review its manifest and report
before separately approving deployment. The benchmark entry point requires
an explicit model output and rejects the serving artifact path.

The benchmark evaluates 11 candidates: Logistic Regression, Decision Tree,
Random Forest, Extra Trees, AdaBoost, SGD Logistic, Passive Aggressive
(SGDClassifier PA-I implementation), Linear SVM, Ridge Classifier, MLP Neural
Network and XGBoost.

## Validation and test discipline

- Target mapping is shared with Phase 1: `<30` => 1, `>30` and `NO` => 0;
  missing/unknown outcomes are excluded and reported.
- Train, validation and test partitions are grouped by `patient_nbr`; the
  same patient cannot occur in multiple partitions.
- `patient_nbr`, `encounter_id`, source label and derived target are excluded
  from model predictors.
- Imputation, scaling and categorical encoding are fitted within each
  training pipeline.
- The MLP candidate does not use scikit-learn's internal row-level
  early-stopping split; stopping decisions must not split encounters from the
  same patient across training and internal validation.
- All 11 candidates are compared on validation data using PR-AUC
  (average precision), with validation F1 as a tie-break.
- The F1-oriented decision threshold is selected using validation data only.
- Only the selected candidate is evaluated on the held-out test partition.
  This avoids choosing a model by looking at test performance.
- A split that leaves a partition with one class fails explicitly rather than
  producing misleading ROC-AUC or threshold results.

## Metrics

The selected model's held-out test report includes accuracy, balanced accuracy,
precision, recall, F1, specificity, ROC-AUC, PR-AUC/average precision,
confusion-matrix counts and Brier score where probability outputs are
available. Descriptive subgroup metrics are reported for gender, race and age;
groups with fewer than 30 rows or only one class are flagged as insufficient.

Brier score is a probability error measure, not proof that a model is
calibrated. Several linear margin estimators do not produce probabilities, so
their decision scores are used for ranking and threshold selection and Brier
score is omitted. Probability calibration and decision-curve analysis remain
separate evaluation work.

## Recorded held-out results

The completed local benchmark report, `reports/model_benchmark.json` (a local
artifact, not required in a fresh clone), records the selected XGBoost model.
Its held-out partition contains 20,153 encounters from 14,304 distinct patients,
with 2,151 positive labels and 18,002 negative labels. The validation-selected
threshold is 0.5579646825790405. The full source contains 101,766 encounters.

| Metric | XGBoost | Constant-score, always-positive baseline |
| --- | ---: | ---: |
| Average precision (PR-AUC) | 0.2062289901 | 0.1067334888 |
| Recall | 0.4077173408 | 1.0000000000 |
| Precision | 0.2001826067 | 0.1067334888 |
| F1 | 0.2685241886 | 0.1928802009 |

XGBoost confusion counts are TP=877, FP=3,504, TN=14,498 and FN=1,274.
The no-skill baseline is calculated from the same held-out partition:
a constant score has average precision equal to prevalence (2,151 / 20,153);
predicting every row as positive gives recall=1, precision=prevalence, and
F1=2×2,151/(20,153+2,151). No candidate model was re-evaluated on the test
partition and no model artifact was changed. The baseline is an explicit
arithmetic comparison rather than a separately trained classifier.

Performance remains modest (especially precision and recall); the research
results do not establish calibration, causal effects, or clinical utility.

## Batch prediction input

Batch prediction requests must include every feature key from the selected
model's feature contract in each record. Use an explicit null for a missing
value when imputation is intended. An omitted key produces a validation error.

The batch API also accepts an optional zero-based `explain_row` index. For a
binary XGBoost artifact, the response includes TreeSHAP contributions for
that row on the log odds scale. The base value, displayed contributions and
remaining contribution sum to the model margin. Streamlit can request an
explanation for a selected result row. Other model types currently return an
explanation availability status and reason while predictions remain available.
The batch response includes `explanation_capability` for all estimators.
Only binary logistic XGBoost currently supports per-record contributions.
These contributions describe model
associations and do not establish clinical causes.

## Model artifact and SHAP

The benchmark retains only the current validation-leading fitted pipeline in
memory while evaluating candidates, rather than keeping all 11 pipelines in
RAM. This reduces peak memory use on local development machines. Tree ensembles
and XGBoost are limited to two parallel workers to avoid oversubscribing
memory on smaller local machines. The selected
pipeline and validation-derived threshold are saved as a joblib artifact. After installing optional ML dependencies:

```bash
pip install -r requirements-ml.txt
python src/explain_model.py \
  --model reports/best_readmission_model.joblib \
  --input data/raw/diabetes_130_raw.csv \
  --output reports/shap_summary.json
```

The SHAP script chooses TreeExplainer, LinearExplainer or a bounded
PermutationExplainer based on the selected estimator. It reports mean
absolute SHAP values for transformed features. SHAP describes model
associations; it does not establish causality or clinical importance.

Set `MLFLOW_TRACKING_URI` to log nested validation runs for all candidates,
the selected model's held-out test metrics, the benchmark report and model
artifact. MLflow and SHAP are optional dependencies and need not be installed
in the lean API/UI containers.

## Research limitations

The dataset has no encounter timestamp for a true temporal split and its label
does not independently prove a 30-day outcome. Do not claim temporal
generalization, clinical validity, calibrated risk, causal drivers or patient
outcome improvement from these experiments. Prediction timing is at discharge,
but each feature still needs a field-level availability review.
