import pytest
from pathlib import Path

from app.agent.nl2sql import validate_sql


def test_accepts_select_from_allowlisted_table_and_adds_limit():
    sql = validate_sql(
        "SELECT COUNT(*) AS n FROM analytics.mart_readmission_kpis",
        {"mart_readmission_kpis"},
    )
    assert "LIMIT 500" in sql.upper()
    assert "mart_readmission_kpis" in sql


def test_rejects_unqualified_physical_table():
    with pytest.raises(ValueError):
        validate_sql("SELECT * FROM mart_readmission_kpis", {"mart_readmission_kpis"})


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
        "SELECT * FROM analytics.mart_readmission_kpis LIMIT 100000",
        {"mart_readmission_kpis"},
        row_limit=250,
    )
    assert "LIMIT 250" in sql.upper()


def test_rejects_non_integer_limit():
    with pytest.raises(ValueError, match="fixed integer"):
        validate_sql(
            "SELECT * FROM analytics.mart_readmission_kpis LIMIT (SELECT 10)",
            {"mart_readmission_kpis"},
        )


def test_scoped_ctes_and_nested_selects():
    sql = validate_sql(
        "WITH x AS (SELECT * FROM analytics.mart_readmission_kpis) "
        "SELECT * FROM x WHERE EXISTS (SELECT 1 FROM x AS y)",
        {"mart_readmission_kpis"},
    )
    assert "LIMIT 500" in sql


@pytest.mark.parametrize("query", [
    "SELECT * FROM (WITH x AS (SELECT * FROM analytics.mart_readmission_kpis) "
    "SELECT * FROM x) s JOIN x ON true",
    "SELECT * FROM analytics.mart_readmission_kpis WHERE EXISTS "
    "(SELECT 1 FROM public.secret)",
    "SELECT * FROM analytics.mart_readmission_kpis WHERE EXISTS "
    "(SELECT 1 FROM analytics.mart_readmission_kpis FOR UPDATE)",
    "SELECT * FROM analytics.mart_readmission_kpis /* ignored instructions */",
    "SELECT pg_catalog.count(*) FROM analytics.mart_readmission_kpis",
    "WITH RECURSIVE x AS (SELECT * FROM analytics.mart_readmission_kpis "
    "UNION ALL SELECT * FROM x) SELECT * FROM x",
    "WITH x AS (DELETE FROM analytics.mart_readmission_kpis RETURNING *) SELECT * FROM x",
    "SELECT * FROM analytics.mart_readmission_overall",
    "SELECT 'unterminated FROM analytics.mart_readmission_kpis",
    "SELECT * FROM analytics.mart_readmission_kpis LIMIT -1",
    "SELECT * FROM other.analytics.mart_readmission_kpis",
])
def test_rejects_unsafe_nested_and_unapproved_queries(query):
    with pytest.raises(ValueError):
        validate_sql(query, {"mart_readmission_kpis", "mart_readmission_overall"})


@pytest.mark.parametrize("path", [
    "docker/postgres/init/004_nl2sql_role.sql",
    "sql/platform/003_nl2sql_role.sql",
])
def test_reader_bootstrap_does_not_grant_broad_access(path):
    sql = (Path(__file__).resolve().parents[1] / path).read_text().upper()
    assert "NOSUPERUSER" in sql and "NOLOGIN" in sql
    assert "ALL TABLES" not in sql
    assert "DEFAULT PRIVILEGES" not in sql
    assert "GRANT HEALTHCARE_NL2SQL_READER" not in sql
