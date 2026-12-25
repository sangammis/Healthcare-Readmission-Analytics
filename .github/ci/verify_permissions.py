"""Check effective privileges on the isolated CI PostgreSQL service."""
import os

import psycopg

MARTS = (
    "mart_readmission_kpis",
    "mart_readmission_by_age",
    "mart_readmission_by_gender",
    "mart_readmission_by_race",
    "mart_readmission_by_length_of_stay",
    "mart_readmission_overall",
)


def connect(role, password_key):
    return psycopg.connect(
        host="localhost", port=5432, dbname="healthcare",
        user=role, password=os.environ[password_key], connect_timeout=5,
    )


def privilege(cursor, schema, table, operation):
    cursor.execute(
        """SELECT has_table_privilege(current_user, c.oid, %s)
           FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname=%s AND c.relname=%s""",
        (operation, schema, table),
    )
    row = cursor.fetchone()
    if row is None:
        raise AssertionError(f"Missing relation {schema}.{table}")
    return row[0]


def expect_denied(connection, statement):
    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute(statement)
    except psycopg.errors.InsufficientPrivilege:
        return
    raise AssertionError("Restricted query unexpectedly succeeded")


with connect("healthcare_loader", "CI_LOADER_PASSWORD") as connection:
    with connection.cursor() as cursor:
        assert privilege(cursor, "raw", "raw_diabetes_encounters", "SELECT")
        assert privilege(cursor, "raw", "raw_diabetes_encounters", "TRUNCATE")
        assert not privilege(cursor, "analytics", MARTS[0], "SELECT")

with connect("healthcare_dbt", "CI_DBT_PASSWORD") as connection:
    with connection.cursor() as cursor:
        assert privilege(cursor, "raw", "raw_diabetes_encounters", "SELECT")
        assert not privilege(cursor, "raw", "raw_diabetes_encounters", "INSERT")
        assert all(privilege(cursor, "analytics", mart, "SELECT") for mart in MARTS)

with connect("healthcare_api", "CI_API_PASSWORD") as connection:
    with connection.cursor() as cursor:
        assert all(privilege(cursor, "analytics", mart, "SELECT") for mart in MARTS)
        assert not privilege(cursor, "raw", "raw_diabetes_encounters", "SELECT")
        assert not privilege(cursor, "analytics", MARTS[0], "INSERT")

with connect("healthcare_query", "CI_QUERY_PASSWORD") as connection:
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute("SET LOCAL ROLE healthcare_nl2sql_reader")
        cursor.execute("SET LOCAL statement_timeout = '5s'")
        assert all(privilege(cursor, "analytics", mart, "SELECT") for mart in MARTS[:5])
        assert not privilege(cursor, "analytics", MARTS[5], "SELECT")
        assert not privilege(cursor, "raw", "raw_diabetes_encounters", "SELECT")
        assert not privilege(cursor, "public", "platform_users", "SELECT")
        assert not privilege(cursor, "analytics", MARTS[0], "INSERT")
        assert not privilege(cursor, "analytics_staging", "stg_diabetes_encounters", "SELECT")
        cursor.execute("SELECT COUNT(*) FROM analytics.mart_readmission_kpis")
        cursor.fetchone()
    expect_denied(connection, "SELECT COUNT(*) FROM analytics_staging.stg_diabetes_encounters")
    expect_denied(connection, "SELECT COUNT(*) FROM raw.raw_diabetes_encounters")
    expect_denied(connection, "SELECT COUNT(*) FROM analytics.mart_readmission_overall")

print("CI service identity permissions verified.")
