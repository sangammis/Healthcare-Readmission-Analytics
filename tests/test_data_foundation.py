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


def test_missing_marker_normalization_trims_whitespace():
    from src.data_foundation import normalize_missing_values

    frame = pd.DataFrame({"race": [" Caucasian ", " ? ", "", "Asian"]})
    normalized = normalize_missing_values(frame)
    assert normalized["race"].iloc[0] == "Caucasian"
    assert pd.isna(normalized["race"].iloc[1])
    assert pd.isna(normalized["race"].iloc[2])


def test_validation_marks_duplicate_and_missing_identifiers_as_blocking():
    frame = pd.DataFrame({
        "encounter_id": [1, 1, None],
        "patient_nbr": [10, None, 12],
        "readmitted": ["<30", "NO", "UNKNOWN"],
    })
    report = validate_dataset(frame)
    assert report["validation_status"] == "failed"
    assert report["duplicate_encounter_id_rows"] == 1
    assert report["missing_encounter_id_rows"] == 1
    assert report["missing_patient_id_rows"] == 1
    assert report["unrecognized_target_label_rows"] == 1


def test_validation_detects_invalid_non_negative_counts():
    frame = pd.DataFrame({
        "encounter_id": [1],
        "patient_nbr": [10],
        "readmitted": ["NO"],
        "num_medications": [-2],
    })
    report = validate_dataset(frame)
    assert report["numeric_range_violations"]["num_medications"] == 1
    assert report["validation_status"] == "failed"


def test_validation_report_records_source_checksum(tmp_path):
    import hashlib
    from src.data_foundation import write_validation_report

    source = tmp_path / "small.csv"
    output = tmp_path / "validation.json"
    pd.DataFrame({
        "encounter_id": [1, 2],
        "patient_nbr": [10, 20],
        "readmitted": ["<30", "NO"],
    }).to_csv(source, index=False)

    report = write_validation_report(source, output)
    assert report["source_file_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert output.is_file()


def test_validation_rejects_non_numeric_ids_and_count_fields():
    frame = pd.DataFrame({
        "encounter_id": ["not-an-id"],
        "patient_nbr": [10],
        "readmitted": ["NO"],
        "num_medications": ["not-a-count"],
    })
    report = validate_dataset(frame)
    assert report["identifier_type_violations"]["encounter_id"] == 1
    assert report["numeric_parse_violations"]["num_medications"] == 1
    assert report["validation_status"] == "failed"
