"""Data contracts and leakage-aware preparation for readmission modelling.

The target is the dataset-defined early-readmission label, not a verified
30-day outcome. All transformations are fitted on training data only.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

TARGET_COLUMN = "readmitted"
PATIENT_ID_COLUMN = "patient_nbr"
ENCOUNTER_ID_COLUMN = "encounter_id"
POSITIVE_LABEL = "<30"
NEGATIVE_LABELS = {">30", "NO"}
VALID_LABELS = {POSITIVE_LABEL, *NEGATIVE_LABELS}
EXPECTED_COLUMNS = {
    "encounter_id", "patient_nbr", "race", "gender", "age", "weight",
    "admission_type_id", "discharge_disposition_id", "admission_source_id",
    "time_in_hospital", "payer_code", "medical_specialty",
    "num_lab_procedures", "num_procedures", "num_medications",
    "number_outpatient", "number_emergency", "number_inpatient",
    "diag_1", "diag_2", "diag_3", "number_diagnoses", "max_glu_serum",
    "A1Cresult", "metformin", "repaglinide", "nateglinide",
    "chlorpropamide", "glimepiride", "acetohexamide", "glipizide",
    "glyburide", "tolbutamide", "pioglitazone", "rosiglitazone",
    "acarbose", "miglitol", "troglitazone", "tolazamide", "examide",
    "citoglipton", "insulin", "glyburide-metformin",
    "glipizide-metformin", "glimepiride-pioglitazone",
    "metformin-rosiglitazone", "metformin-pioglitazone",
    "change", "diabetesMed", "readmitted",
}
NON_NEGATIVE_COUNT_COLUMNS = {
    "num_lab_procedures", "num_procedures", "num_medications",
    "number_outpatient", "number_emergency", "number_inpatient",
}
POSITIVE_COUNT_COLUMNS = {"time_in_hospital", "number_diagnoses"}
MISSING_TEXT_MARKERS = frozenset({"", "?"})
# Default string NA tokens used by the training pd.read_csv call.
TRAINING_CSV_NA_VALUES = frozenset({
    "", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan",
    "1.#IND", "1.#QNAN", "<NA>", "N/A", "NA", "NULL", "NaN", "None",
    "n/a", "nan", "null",
})


def normalize_feature_value(value):
    """Mirror CSV NA recognition followed by training text normalization."""
    if isinstance(value, str):
        # read_csv recognizes exact tokens before normalize_missing_values
        # strips whitespace. Padded tokens remain text after stripping.
        if value in TRAINING_CSV_NA_VALUES:
            return float("nan")
        value = value.strip()
        if value in MISSING_TEXT_MARKERS:
            return float("nan")
    return value


def normalize_missing_values(frame: pd.DataFrame) -> pd.DataFrame:
    """Trim text fields and convert blank/? markers to pandas NA."""
    result = frame.copy()
    text_columns = result.select_dtypes(include=["object", "string"]).columns
    for column in text_columns:
        values = result[column].astype("string").str.strip()
        result[column] = values.mask(values.isin(MISSING_TEXT_MARKERS), pd.NA)
    return result


def build_target(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Map known labels and remove missing/unknown outcomes from modelling."""
    if TARGET_COLUMN not in frame.columns:
        raise ValueError(f"Required target column '{TARGET_COLUMN}' is missing")

    result = normalize_missing_values(frame)
    labels = result[TARGET_COLUMN].astype("string").str.strip()
    mapping = {POSITIVE_LABEL: 1, ">30": 0, "NO": 0}
    target = labels.map(mapping)
    unknown = int(target.isna().sum())
    result = result.loc[target.notna()].copy()
    result["target_early_readmission"] = target.loc[target.notna()].astype("int8")
    counts = {
        "rows_received": int(len(frame)),
        "rows_retained": int(len(result)),
        "positive_rows": int(result["target_early_readmission"].sum()),
        "negative_rows": int((result["target_early_readmission"] == 0).sum()),
        "unknown_or_missing_target_rows_excluded": unknown,
    }
    return result, counts


def validate_dataset(frame: pd.DataFrame) -> dict[str, Any]:
    """Return structural, identifier, target and basic numeric-range checks."""
    normalized = normalize_missing_values(frame)
    missing_columns = sorted(EXPECTED_COLUMNS - set(normalized.columns))
    unexpected_columns = sorted(set(normalized.columns) - EXPECTED_COLUMNS)
    blocking_issues: list[str] = []
    warnings: list[str] = []

    if missing_columns:
        blocking_issues.append("Missing required columns: " + ", ".join(missing_columns))

    labels = (
        normalized[TARGET_COLUMN].astype("string").str.strip()
        if TARGET_COLUMN in normalized.columns else pd.Series(dtype="string")
    )
    label_counts = {
        str(k): int(v)
        for k, v in labels.value_counts(dropna=False).items()
    }
    unrecognized_labels = int((labels.notna() & ~labels.isin(VALID_LABELS)).sum())
    missing_target_rows = int(labels.isna().sum())
    if unrecognized_labels or missing_target_rows:
        warnings.append(
            f"{unrecognized_labels + missing_target_rows} rows have missing or "
            "unrecognized target labels and will be excluded from modelling"
        )
    if TARGET_COLUMN in normalized.columns and labels.isin(VALID_LABELS).sum() == 0:
        blocking_issues.append("No recognized target labels are available")

    identifier_type_violations: dict[str, int] = {}
    parsed_identifiers: dict[str, pd.Series] = {}
    for column in (ENCOUNTER_ID_COLUMN, PATIENT_ID_COLUMN):
        if column not in normalized.columns:
            continue
        parsed = pd.to_numeric(normalized[column], errors="coerce")
        invalid = int((normalized[column].notna() & parsed.isna()).sum())
        non_integer = int((parsed.notna() & (parsed % 1 != 0)).sum())
        non_positive = int((parsed.notna() & (parsed <= 0)).sum())
        if invalid or non_integer or non_positive:
            identifier_type_violations[column] = invalid + non_integer + non_positive
            blocking_issues.append(
                f"{column} has {invalid} non-numeric, {non_integer} non-integer "
                f"and {non_positive} non-positive values"
            )
        parsed_identifiers[column] = parsed

    duplicate_encounters = None
    missing_encounter_ids = None
    if ENCOUNTER_ID_COLUMN in normalized.columns:
        encounter_ids = normalized[ENCOUNTER_ID_COLUMN]
        parsed_encounters = parsed_identifiers[ENCOUNTER_ID_COLUMN]
        duplicate_encounters = int(parsed_encounters.dropna().duplicated().sum())
        missing_encounter_ids = int(encounter_ids.isna().sum())
        if duplicate_encounters:
            blocking_issues.append(f"{duplicate_encounters} duplicate encounter IDs found")
        if missing_encounter_ids:
            blocking_issues.append(f"{missing_encounter_ids} encounter IDs are missing")

    duplicate_patient_encounters = None
    missing_patient_ids = None
    if PATIENT_ID_COLUMN in normalized.columns:
        missing_patient_ids = int(normalized[PATIENT_ID_COLUMN].isna().sum())
        if missing_patient_ids:
            blocking_issues.append(f"{missing_patient_ids} patient IDs are missing")
    if {PATIENT_ID_COLUMN, ENCOUNTER_ID_COLUMN}.issubset(normalized.columns):
        identifier_pairs = pd.DataFrame({
            PATIENT_ID_COLUMN: parsed_identifiers[PATIENT_ID_COLUMN],
            ENCOUNTER_ID_COLUMN: parsed_identifiers[ENCOUNTER_ID_COLUMN],
        }).dropna()
        duplicate_patient_encounters = int(
            identifier_pairs.duplicated(
                [PATIENT_ID_COLUMN, ENCOUNTER_ID_COLUMN]
            ).sum()
        )
        if duplicate_patient_encounters:
            blocking_issues.append(
                f"{duplicate_patient_encounters} duplicate patient/encounter pairs found"
            )

    numeric_range_violations: dict[str, int] = {}
    numeric_parse_violations: dict[str, int] = {}
    numeric_integer_violations: dict[str, int] = {}
    for column in NON_NEGATIVE_COUNT_COLUMNS | POSITIVE_COUNT_COLUMNS:
        if column not in normalized.columns:
            continue
        values = normalized[column]
        numeric = pd.to_numeric(values, errors="coerce")
        parse_errors = int((values.notna() & numeric.isna()).sum())
        non_integer = int((numeric.notna() & (numeric % 1 != 0)).sum())
        minimum = 1 if column in POSITIVE_COUNT_COLUMNS else 0
        out_of_range = int((numeric.notna() & (numeric < minimum)).sum())
        if parse_errors:
            numeric_parse_violations[column] = parse_errors
            blocking_issues.append(
                f"{parse_errors} non-numeric values found in {column}"
            )
        if non_integer:
            numeric_integer_violations[column] = non_integer
            blocking_issues.append(
                f"{non_integer} non-integer values found in {column}"
            )
        if out_of_range:
            numeric_range_violations[column] = out_of_range
            blocking_issues.append(
                f"{out_of_range} values in {column} are below the allowed minimum {minimum}"
            )

    if unexpected_columns:
        warnings.append("Unexpected columns present: " + ", ".join(unexpected_columns))

    return {
        "validation_status": "passed" if not blocking_issues else "failed",
        "blocking_issues": blocking_issues,
        "warnings": warnings,
        "row_count": int(len(normalized)),
        "column_count": int(len(normalized.columns)),
        "missing_required_columns": missing_columns,
        "unexpected_columns": unexpected_columns,
        "duplicate_encounter_id_rows": duplicate_encounters,
        "duplicate_patient_encounter_pairs": duplicate_patient_encounters,
        "missing_encounter_id_rows": missing_encounter_ids,
        "missing_patient_id_rows": missing_patient_ids,
        "identifier_type_violations": identifier_type_violations,
        "numeric_parse_violations": numeric_parse_violations,
        "numeric_integer_violations": numeric_integer_violations,
        "numeric_range_violations": numeric_range_violations,
        "target_label_counts_including_missing": label_counts,
        "unrecognized_target_label_rows": unrecognized_labels,
        "missing_target_rows": missing_target_rows,
        "missing_values_by_column": {
            str(k): int(v)
            for k, v in normalized.isna().sum().items()
            if int(v) > 0
        },
    }


def grouped_train_validation_test_split(
    frame: pd.DataFrame,
    test_size: float = 0.20,
    validation_size: float = 0.20,
    random_state: int = 42,
) -> dict[str, pd.DataFrame]:
    """Split by patient; validation_size is a fraction of the development set."""
    if PATIENT_ID_COLUMN not in frame.columns:
        raise ValueError(f"Required grouping column '{PATIENT_ID_COLUMN}' is missing")
    if frame[PATIENT_ID_COLUMN].isna().any():
        raise ValueError("Missing patient_nbr values must be resolved before splitting")
    if not 0 < test_size < 1 or not 0 < validation_size < 1:
        raise ValueError("test_size and validation_size must both be between 0 and 1")
    if frame[PATIENT_ID_COLUMN].nunique() < 3:
        raise ValueError("At least three distinct patients are required for splitting")

    first = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=random_state)
    dev_idx, test_idx = next(first.split(frame, groups=frame[PATIENT_ID_COLUMN]))
    development = frame.iloc[dev_idx]
    test = frame.iloc[test_idx]

    second = GroupShuffleSplit(
        n_splits=1, test_size=validation_size, random_state=random_state + 1
    )
    train_idx, val_idx = next(
        second.split(development, groups=development[PATIENT_ID_COLUMN])
    )
    result = {
        "train": development.iloc[train_idx].copy().reset_index(drop=True),
        "validation": development.iloc[val_idx].copy().reset_index(drop=True),
        "test": test.copy().reset_index(drop=True),
    }
    patient_sets = {
        name: set(part[PATIENT_ID_COLUMN].tolist())
        for name, part in result.items()
    }
    if (
        patient_sets["train"] & patient_sets["validation"]
        or patient_sets["train"] & patient_sets["test"]
        or patient_sets["validation"] & patient_sets["test"]
    ):
        raise RuntimeError("Patient overlap detected across data partitions")
    if any(part.empty for part in result.values()):
        raise ValueError("A split partition is empty; adjust split settings or dataset")
    return result


def build_preprocessor(training_frame: pd.DataFrame) -> ColumnTransformer:
    """Build a preprocessing blueprint; IDs and target are excluded."""
    excluded = {
        TARGET_COLUMN, "target_early_readmission",
        PATIENT_ID_COLUMN, ENCOUNTER_ID_COLUMN,
    }
    feature_frame = training_frame.drop(
        columns=[column for column in excluded if column in training_frame.columns]
    )
    numeric = feature_frame.select_dtypes(include=["number", "bool"]).columns.tolist()
    categorical = [column for column in feature_frame.columns if column not in numeric]

    numeric_pipeline = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
    ])
    categorical_pipeline = Pipeline([
        ("imputer", SimpleImputer(strategy="constant", fill_value="Unknown")),
        ("onehot", OneHotEncoder(handle_unknown="ignore")),
    ])
    return ColumnTransformer([
        ("numeric", numeric_pipeline, numeric),
        ("categorical", categorical_pipeline, categorical),
    ], remainder="drop")


def write_validation_report(
    csv_path: str | Path,
    output_path: str | Path,
) -> dict[str, Any]:
    """Validate a CSV and write a JSON report without training or splitting."""
    data = pd.read_csv(csv_path, low_memory=False)
    report = validate_dataset(data)
    digest = hashlib.sha256()
    with Path(csv_path).open("rb") as source_file:
        for chunk in iter(lambda: source_file.read(1024 * 1024), b""):
            digest.update(chunk)
    report["source_file"] = str(csv_path)
    report["source_file_sha256"] = digest.hexdigest()
    report["target_contract"] = (
        "'<30' -> 1; '>30' and 'NO' -> 0; missing/unknown labels excluded"
    )
    report["prediction_timing"] = "At discharge"
    report["outcome_caveat"] = (
        "The source label is dataset-defined; exact readmission timestamps are "
        "not present to independently verify a strict 30-day outcome."
    )
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
