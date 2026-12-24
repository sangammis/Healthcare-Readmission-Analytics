"""Exercise dbt test logic on synthetic SQLite data with PostgreSQL shims.

This does not validate PostgreSQL syntax, permissions, locking or dbt execution.
"""
from collections import Counter
import json
from pathlib import Path
import re
import sqlite3

import jinja2
import pytest

ROOT = Path(__file__).resolve().parents[1]
MARTS = {
    "mart_readmission_kpis": ["admission_type_id", "discharge_disposition_id"],
    "mart_readmission_by_age": ["age_band"],
    "mart_readmission_by_gender": ["gender"],
    "mart_readmission_by_race": ["race"],
    "mart_readmission_by_length_of_stay": ["length_of_stay_days"],
}


def render_test(name):
    env = jinja2.Environment()
    template = env.from_string((ROOT / "dbt/tests" / (name + ".sql")).read_text())
    sql = template.render(ref=lambda name: name,
                          source=lambda source, table: table)
    sql = sql.replace("early_readmission_encounters::numeric",
                      "cast(early_readmission_encounters as real)")
    sql = sql.replace("::bigint", "")
    # SQLite lacks EXCEPT ALL; duplicate mart keys are tested independently.
    sql = sql.replace("except all", "except")
    sql = re.sub(r"(trim\(\w+\)) !~ ('[^']*')", r"not regexp(\2, \1)", sql)
    return sql


@pytest.fixture
def warehouse():
    db = sqlite3.connect(":memory:")
    db.create_function("jsonb_build_array", -1, lambda *v: json.dumps(v))
    db.create_function("regexp", 2, lambda p, v: bool(re.search(p, v or "")))
    db.create_function("btrim", 1, lambda v: v.strip() if v is not None else None)
    db.execute("""create table stg_diabetes_encounters (
        encounter_id integer, patient_nbr integer, target_early_readmission integer,
        admission_type_id text, discharge_disposition_id text, age_band text,
        gender text, race text, length_of_stay_days integer, lab_procedure_count integer,
        procedure_count integer, medication_count integer, outpatient_visits integer,
        emergency_visits integer, inpatient_visits integer, diagnosis_count integer)""")
    rows = [(i, i, i % 2, "1", "2", "A" if i <= 30 else "B",
             "F", "R", 3, 1, 1, 1, 0, 0, 0, 1) for i in range(1, 36)]
    rows.append((36, 36, None, "1", "2", "A", "F", "R", 3, 1, 1, 1, 0, 0, 0, 1))
    db.executemany("insert into stg_diabetes_encounters values (" + ",".join("?" * 16) + ")", rows)
    db.execute("create table raw_diabetes_encounters (encounter_id text, patient_nbr text, readmitted text)")
    db.executemany("insert into raw_diabetes_encounters values (?, ?, ?)",
                   [(str(i), str(i), None if i == 36 else "<30" if i % 2 else "NO")
                    for i in range(1, 37)])
    for mart, keys in MARTS.items():
        db.execute(f"create table {mart} (" + ",".join(keys) +
                   ", eligible_encounters integer, early_readmission_encounters integer,"
                   " early_readmission_rate real)")
        indexes = {"admission_type_id": 3, "discharge_disposition_id": 4, "age_band": 5,
                   "gender": 6, "race": 7, "length_of_stay_days": 8}
        counts, positives = Counter(), Counter()
        for row in rows:
            if row[2] is not None:
                key = tuple(row[indexes[k]] for k in keys)
                counts[key] += 1
                positives[key] += row[2]
        for key, n in counts.items():
            if n >= 30:
                values = (*key, n, positives[key], positives[key] / n)
                db.execute(f"insert into {mart} values (" + ",".join("?" * len(values)) + ")", values)
    yield db
    db.close()


def test_reconciliation_accounts_for_unknown_targets_and_suppressed_groups(warehouse):
    for name in ["raw_source_contract", "raw_to_staging_reconciliation",
                 "staging_count_contract", "mart_contract", "mart_reconciliation"]:
        assert warehouse.execute(render_test(name)).fetchall() == []
    warehouse.execute("update mart_readmission_by_age set eligible_encounters = 31")
    assert warehouse.execute(render_test("mart_reconciliation")).fetchall()


def test_quality_checks_detect_bad_labels_counts_and_duplicate_keys(warehouse):
    warehouse.execute("update raw_diabetes_encounters set readmitted='unexpected' where encounter_id='1'")
    assert warehouse.execute(render_test("raw_source_contract")).fetchall()
    warehouse.execute("update stg_diabetes_encounters set inpatient_visits=-1 where encounter_id=1")
    assert warehouse.execute(render_test("staging_count_contract")).fetchall()
    warehouse.execute("update mart_readmission_by_gender set early_readmission_rate=1.2")
    assert warehouse.execute(render_test("mart_contract")).fetchall()
    warehouse.execute("insert into mart_readmission_by_age select * from mart_readmission_by_age")
    assert warehouse.execute(render_test("mart_contract")).fetchall()
