import pytest
from app.agent.nl2sql import validate_sql

def test_accepts_select_from_allowlisted_table_and_adds_limit():
    sql = validate_sql("SELECT COUNT(*) AS n FROM hospital_kpis", {"hospital_kpis"})
    assert "LIMIT 500" in sql.upper()

def test_rejects_mutation_and_unapproved_tables():
    with pytest.raises(ValueError):
        validate_sql("DELETE FROM hospital_kpis", {"hospital_kpis"})
    with pytest.raises(ValueError):
        validate_sql("SELECT * FROM users", {"hospital_kpis"})

def test_rejects_multiple_statements_and_dangerous_functions():
    with pytest.raises(ValueError):
        validate_sql("SELECT * FROM hospital_kpis; DROP TABLE hospital_kpis", {"hospital_kpis"})
    with pytest.raises(ValueError):
        validate_sql("SELECT pg_sleep(20) FROM hospital_kpis", {"hospital_kpis"})
