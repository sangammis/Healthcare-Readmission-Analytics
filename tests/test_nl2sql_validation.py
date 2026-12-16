import pytest

from app.agent.nl2sql import validate_sql


def test_accepts_select_from_allowlisted_table_and_adds_limit():
    sql = validate_sql(
        "SELECT COUNT(*) AS n FROM analytics.mart_readmission_kpis",
        {"mart_readmission_kpis"},
    )
    assert "LIMIT 500" in sql.upper()
    assert "mart_readmission_kpis" in sql


def test_accepts_unqualified_table_in_approved_schema():
    sql = validate_sql(
        "SELECT admission_type_id FROM mart_readmission_kpis",
        {"mart_readmission_kpis"},
    )
    assert "LIMIT 500" in sql.upper()


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM mart_readmission_kpis",
        "UPDATE mart_readmission_kpis SET early_readmission_rate = 0",
        "INSERT INTO mart_readmission_kpis VALUES (1)",
        "DROP TABLE mart_readmission_kpis",
        "SELECT * INTO copied_table FROM mart_readmission_kpis",
        "SELECT * FROM analytics.mart_readmission_kpis FOR UPDATE",
        "SELECT * FROM public.mart_readmission_kpis",
        "SELECT * FROM secret_schema.mart_readmission_kpis",
        "SELECT * FROM users",
        "SELECT pg_sleep(20) FROM mart_readmission_kpis",
        "SELECT nextval('some_sequence') FROM mart_readmission_kpis",
        "SELECT * FROM mart_readmission_kpis; DROP TABLE mart_readmission_kpis",
    ],
)
def test_rejects_unsafe_or_unapproved_sql(query):
    with pytest.raises(ValueError):
        validate_sql(query, {"mart_readmission_kpis"})


def test_rejects_select_without_approved_table():
    with pytest.raises(ValueError, match="approved analytics table"):
        validate_sql("SELECT 1", {"mart_readmission_kpis"})


def test_caps_user_supplied_limit():
    sql = validate_sql(
        "SELECT * FROM mart_readmission_kpis LIMIT 100000",
        {"mart_readmission_kpis"},
        row_limit=250,
    )
    assert "LIMIT 250" in sql.upper()


def test_rejects_non_integer_limit():
    with pytest.raises(ValueError, match="fixed integer"):
        validate_sql(
            "SELECT * FROM mart_readmission_kpis LIMIT (SELECT 10)",
            {"mart_readmission_kpis"},
        )
