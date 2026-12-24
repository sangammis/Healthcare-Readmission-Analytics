"""Synthetic SQL contract tests; SQLite shims do not validate PostgreSQL."""
from pathlib import Path
import sqlite3

import jinja2
import pytest

ROOT = Path(__file__).resolve().parents[1]


def render(path):
    template = jinja2.Environment().from_string((ROOT / path).read_text())
    return template.render(config=lambda **kwargs: "", overall_mart_grants=lambda: {},
                           restrict_overall_mart=lambda: "",
                           source=lambda *args: "raw_rows",
                           ref=lambda name: "stage" if name == "stg_diabetes_encounters" else "main.overall")


def model_sql():
    sql = render("dbt/models/marts/mart_readmission_overall.sql")
    return sql.replace("eligible.early_readmission_encounters::numeric",
                       "cast(eligible.early_readmission_encounters as real)").replace(
                           "length_of_stay_days::numeric", "cast(length_of_stay_days as real)")


@pytest.fixture
def database():
    db = sqlite3.connect(":memory:")
    db.execute("create table raw_rows (encounter_id text, readmitted text)")
    db.execute("create table stage (target_early_readmission integer, length_of_stay_days integer)")
    yield db
    db.close()


def test_empty_overall_has_one_row_and_null_measures(database):
    assert database.execute(model_sql()).fetchall() == [(0, 0, 0, None, None)]


def test_overall_uses_unsuppressed_eligible_records(database):
    database.executemany("insert into raw_rows values (?, ?)", [
        ("1", "<30"), ("2", "NO"), ("3", ">30"), ("4", None), (None, "<30")])
    database.executemany("insert into stage values (?, ?)", [
        (1, 2), (0, 4), (0, None), (None, 9)])
    result = database.execute(model_sql()).fetchone()
    assert result[:3] == (5, 3, 1)
    assert result[3] == pytest.approx(1 / 3)
    assert result[4] == 3
    database.execute("create table overall as " + model_sql())
    reconciliation = render("dbt/tests/overall_mart_reconciliation.sql").replace(
        "length_of_stay_days::numeric", "cast(length_of_stay_days as real)")
    assert database.execute(reconciliation).fetchall() == []
    database.execute("update overall set eligible_encounters=2")
    assert database.execute(reconciliation).fetchall()


def test_access_does_not_extend_nl2sql_allowlist():
    model = (ROOT / "dbt/models/marts/mart_readmission_overall.sql").read_text()
    macro = (ROOT / "dbt/macros/overall_mart_access.sql").read_text()
    config = (ROOT / "app/config.py").read_text()
    assert "overall_mart_grants()" in model and "restrict_overall_mart()" in model
    assert "from public, healthcare_nl2sql_reader" in macro
    assert "healthcare_api" in macro and "not var('validation_namespace'" in macro
    assert "mart_readmission_overall" not in config


def test_contract_detects_invalid_counts_rates_and_row_cardinality(database):
    database.execute("create table overall (total_encounters integer, eligible_encounters integer, "
                     "early_readmission_encounters integer, early_readmission_rate real, "
                     "average_length_of_stay_days real)")
    contract = render("dbt/tests/overall_mart_contract.sql").replace(
        "early_readmission_encounters::numeric", "cast(early_readmission_encounters as real)")
    assert database.execute(contract).fetchall() == [("row_count",)]
    database.execute("insert into overall values (10, 8, 2, 0.25, 3)")
    assert database.execute(contract).fetchall() == []
    database.execute("update overall set early_readmission_rate=0.5")
    assert database.execute(contract).fetchall() == [("invalid_values",)]
    database.execute("update overall set early_readmission_encounters=9, early_readmission_rate=1.1")
    assert database.execute(contract).fetchall() == [("invalid_values",)]
    database.execute("insert into overall values (0, 0, 0, null, null)")
    assert ("row_count",) in database.execute(contract).fetchall()
