# Data contract — Diabetes readmission dataset

## Intended prediction point

The model's prediction point is **at discharge**. Features must be known and
available by the time the patient is discharged. This is a retrospective
decision-support research prototype, not a clinical decision system.

## Target definition

The source column is `readmitted`, with three documented values:

| Source value | Binary target | Interpretation |
|---|---:|---|
| `<30` | 1 | Dataset-defined early-readmission class |
| `>30` | 0 | Not in the dataset's early-readmission class |
| `NO` | 0 | No readmission recorded in the source label |
| Missing / unrecognized | Excluded | Outcome cannot be safely assigned |

**Important limitation:** the source schema does not include exact subsequent
readmission timestamps. Therefore, this project must not claim that it has
independently verified a strict 30-day outcome. Preferred wording is
“discharge-time prediction of the dataset-defined early-readmission outcome.”
The original label and the mapping must remain auditable.

## Identifiers and grouping

- `encounter_id`: encounter identifier; never a model predictor.
- `patient_nbr`: patient identifier used only to group encounters during
  train/validation/test partitioning; never a model predictor.
- A patient's encounters must not be distributed across multiple partitions.
- Missing patient identifiers are rejected by the split function until a
  documented resolution policy is approved.

## Feature availability and leakage controls

- Only fields available at discharge may be considered as predictors.
- `readmitted` and the derived target are labels, never predictors.
- Identifiers are never predictors.
- Missing marker `?` is converted to missing data. Forward-fill is prohibited
  because it can propagate another row's value and create order-dependent
  contamination.
- Imputation, scaling and categorical encoding are fitted on training data
  only, then applied to validation/test data.
- Each candidate field must be reviewed for discharge-time availability before
  model training. The fact that a column exists in the retrospective dataset
  does not by itself prove it is available in a live workflow.

## Validation requirements

The validation report records:
- row and column counts;
- missing and unexpected columns;
- missing values by column;
- target label counts including missing labels;
- duplicate encounter identifiers and duplicate patient/encounter pairs;
- missing patient identifiers.

The project must report excluded target rows and class prevalence for each
partition. Patient separation takes priority over forcing exact class balance.
No temporal split is claimed because the source schema has no encounter date.

## Dataset provenance

The source is the UCI Machine Learning Repository's Diabetes 130-US Hospitals
for Years 1999-2008 dataset (DOI: 10.24432/C5230J), licensed CC BY 4.0 by UCI.
See [dataset provenance and attribution](dataset_provenance.md) for the full
citation and associated publication. The validation report records the local
CSV's SHA-256 checksum; compare it with an upstream download before claiming
byte-for-byte identity.
