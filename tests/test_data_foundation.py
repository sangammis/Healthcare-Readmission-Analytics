import pandas as pd
import pytest

from src.data_foundation import (
    build_preprocessor,
    build_target,
    grouped_train_validation_test_split,
    validate_dataset,
)


def test_target_mapping_excludes_unknown_labels():
    frame = pd.DataFrame({
        "patient_nbr": [1, 2, 3, 4],
        "readmitted": ["<30", ">30", "NO", "?"],
    })
    prepared, counts = build_target(frame)
    assert prepared["target_early_readmission"].tolist() == [1, 0, 0]
    assert counts["unknown_or_missing_target_rows_excluded"] == 1


def test_target_does_not_treat_unrecognized_label_as_negative():
    frame = pd.DataFrame({"readmitted": ["<30", "UNKNOWN"]})
    prepared, counts = build_target(frame)
    assert len(prepared) == 1
    assert counts["negative_rows"] == 0


def test_patient_groups_do_not_cross_partitions():
    rows = []
    for patient in range(1, 101):
        for encounter in range(2):
            rows.append({
                "patient_nbr": patient,
                "encounter_id": patient * 10 + encounter,
                "feature": patient + encounter,
                "readmitted": "<30" if patient % 4 == 0 else "NO",
                "target_early_readmission": 1 if patient % 4 == 0 else 0,
            })
    partitions = grouped_train_validation_test_split(pd.DataFrame(rows))
    groups = {k: set(v.patient_nbr) for k, v in partitions.items()}
    assert groups["train"].isdisjoint(groups["validation"])
    assert groups["train"].isdisjoint(groups["test"])
    assert groups["validation"].isdisjoint(groups["test"])


def test_split_rejects_missing_patient_identifier():
    frame = pd.DataFrame({"patient_nbr": [1, None, 2], "feature": [1, 2, 3]})
    with pytest.raises(ValueError, match="Missing patient_nbr"):
        grouped_train_validation_test_split(frame)


def test_preprocessor_excludes_identifiers_and_target():
    frame = pd.DataFrame({
        "patient_nbr": [1, 2, 3],
        "encounter_id": [10, 20, 30],
        "target_early_readmission": [0, 1, 0],
        "readmitted": ["NO", "<30", "NO"],
        "age": [40, 50, None],
        "gender": ["F", "M", "F"],
    })
    transformer = build_preprocessor(frame)
    transformed = transformer.fit_transform(frame)
    assert transformed.shape[0] == len(frame)
    selected_columns = set()
    for _, _, columns in transformer.transformers:
        selected_columns.update(columns)
    assert "patient_nbr" not in selected_columns
    assert "encounter_id" not in selected_columns
    assert "target_early_readmission" not in selected_columns
    assert "readmitted" not in selected_columns


def test_validation_reports_required_columns_and_duplicates():
    frame = pd.DataFrame({
        "encounter_id": [1, 1],
        "patient_nbr": [10, 10],
        "readmitted": ["<30", "NO"],
    })
    report = validate_dataset(frame)
    assert "age" in report["missing_required_columns"]
    assert report["duplicate_encounter_id_rows"] == 1
