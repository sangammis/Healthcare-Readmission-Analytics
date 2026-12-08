"""Data contracts and leakage-aware preparation for readmission modelling.

The target is the dataset-defined early-readmission label, not a verified
30-day outcome. All transformations are fitted on training data only.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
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


def normalize_missing_values(frame: pd.DataFrame) -> pd.DataFrame:
    """Convert source missing markers to pandas NA without forward filling."""
    result = frame.copy()
    return result.replace({"?": pd.NA, "": pd.NA, " ": pd.NA})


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
    """Return a non-mutating structural and quality summary."""
    normalized = normalize_missing_values(frame)
    missing_columns = sorted(EXPECTED_COLUMNS - set(normalized.columns))
    unexpected_columns = sorted(set(normalized.columns) - EXPECTED_COLUMNS)
    labels = (
        normalized[TARGET_COLUMN].astype("string").str.strip()
        if TARGET_COLUMN in normalized.columns else pd.Series(dtype="string")
    )
    label_counts = {str(k): int(v) for k, v in labels.value_counts(dropna=False).items()}
    duplicate_encounters = (
        int(normalized[ENCOUNTER_ID_COLUMN].duplicated().sum())
        if ENCOUNTER_ID_COLUMN in normalized.columns else None
    )
    duplicate_patient_encounters = None
    if {PATIENT_ID_COLUMN, ENCOUNTER_ID_COLUMN}.issubset(normalized.columns):
        duplicate_patient_encounters = int(
            normalized.duplicated([PATIENT_ID_COLUMN, ENCOUNTER_ID_COLUMN]).sum()
        )
    return {
        "row_count": int(len(normalized)),
        "column_count": int(len(normalized.columns)),
        "missing_required_columns": missing_columns,
        "unexpected_columns": unexpected_columns,
        "duplicate_encounter_id_rows": duplicate_encounters,
        "duplicate_patient_encounter_pairs": duplicate_patient_encounters,
        "missing_patient_id_rows": (
            int(normalized[PATIENT_ID_COLUMN].isna().sum())
            if PATIENT_ID_COLUMN in normalized.columns else None
        ),
        "target_label_counts_including_missing": label_counts,
        "missing_values_by_column": {
            str(k): int(v) for k, v in normalized.isna().sum().items()
            if int(v) > 0
        },
    }


def grouped_train_validation_test_split(
    frame: pd.DataFrame,
    test_size: float = 0.20,
    validation_size: float = 0.20,
    random_state: int = 42,
) -> dict[str, pd.DataFrame]:
    """Split by patient so no patient can appear in multiple partitions.

    validation_size is the fraction of the remaining development partition.
    The returned partitions are reset-index copies. Class balance is reported
    separately rather than sacrificing patient separation.
    """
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
    """Build a train-fitted preprocessing blueprint; IDs and target are excluded."""
    excluded = {
        TARGET_COLUMN, "target_early_readmission",
        PATIENT_ID_COLUMN, ENCOUNTER_ID_COLUMN,
    }
    feature_frame = training_frame.drop(
        columns=[c for c in excluded if c in training_frame.columns]
    )
    numeric = feature_frame.select_dtypes(include=["number", "bool"]).columns.tolist()
    categorical = [c for c in feature_frame.columns if c not in numeric]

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


def write_validation_report(csv_path: str | Path, output_path: str | Path) -> dict[str, Any]:
    """Validate a CSV and write a JSON report. Does not train or split models."""
    data = pd.read_csv(csv_path, low_memory=False)
    report = validate_dataset(data)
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
