"""No live database or external credentials are used."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml

from app.config import Settings
from app.security import LoginLimiter

ROOT = Path(__file__).resolve().parents[1]


def test_restricted_connections_never_fall_back_to_operator_credentials(tmp_path):
    secret = tmp_path / "api"
    secret.write_text("synthetic-api")
    settings = Settings(_env_file=None, db_host="postgres", db_user="healthcare_app",
                        db_password="operator-only", database_url="operator-dsn",
                        api_db_password_file=str(secret))
    assert settings.api_database_connection_kwargs()["user"] == "healthcare_api"
    assert settings.api_database_connection_kwargs()["password"] == "synthetic-api"
    with pytest.raises(RuntimeError):
        settings.query_database_connection_kwargs()
    with pytest.raises(RuntimeError):
        Settings(_env_file=None, db_host="postgres", db_password="operator-only").api_database_connection_kwargs()
    assert settings.database_connection_kwargs()["conninfo"] == "operator-dsn"


def test_key_strength_and_missing_files_fail_closed(tmp_path):
    key = tmp_path / "key"
    key.write_text("short")
    with pytest.raises(RuntimeError):
        Settings(_env_file=None, jwt_secret_file=str(key)).signing_key()
    with pytest.raises(RuntimeError):
        Settings(_env_file=None, jwt_secret_file=str(tmp_path / "missing")).signing_key()


def test_limiter_global_bound_and_expiration(monkeypatch):
    import app.security as security
    now = [0]
    monkeypatch.setattr(security, "monotonic", lambda: now[0])
    limiter = LoginLimiter(per_client=2, global_limit=3, window=60, max_clients=2)
    assert limiter.allow("a") and limiter.allow("a") and not limiter.allow("a")
    assert limiter.allow("b") and not limiter.allow("c")
    now[0] = 61
    assert limiter.allow("c")


def test_compose_does_not_pass_admin_secrets_to_api_or_ui():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    for name in ("api", "ui"):
        service = compose["services"][name]
        assert "env_file" not in service
        assert not {"DB_PASSWORD", "DB_USER", "DATABASE_URL", "POSTGRES_PASSWORD"} & set(service["environment"])
        assert "healthcare_app" not in str(service["environment"])
    assert set(compose["services"]["api"]["secrets"]) == {"api_db_password", "api_jwt_secret"}
    assert compose["services"]["ui"]["ports"][0].startswith("${UI_BIND_ADDRESS:-127.0.0.1}")
    assert compose["services"]["api"]["environment"]["ENABLE_NL2SQL"] == "false"


def test_grants_persist_and_do_not_expand_query_reader():
    macro = (ROOT / "dbt/macros/mart_grants.sql").read_text()
    overall = (ROOT / "dbt/macros/overall_mart_access.sql").read_text()
    sql = (ROOT / "sql/security/001_api_identities.sql").read_text()
    assert "healthcare_api" in macro and "healthcare_api" in overall
    assert "from public, healthcare_nl2sql_reader" in overall
    assert "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS" in sql
    assert "WITH INHERIT FALSE, SET TRUE" in sql
    assert "has_any_column_privilege" in sql and "has_schema_privilege" in sql
    assert "ALTER ROLE healthcare_app" not in sql


@pytest.mark.parametrize("query", [
    "WITH x AS (SELECT * FROM analytics.mart_readmission_kpis) SELECT * FROM public.x",
    "WITH x AS (DELETE FROM analytics.mart_readmission_kpis RETURNING *) SELECT * FROM x",
    "SELECT * FROM analytics.mart_readmission_overall",
    "SELECT * FROM public.platform_users",
    "SELECT * FROM public.knowledge_chunks",
    "SELECT * FROM raw.raw_diabetes_encounters",
])
def test_query_rejects_write_and_non_allowlisted_relations(query):
    from app.agent.nl2sql import validate_sql
    with pytest.raises(ValueError):
        validate_sql(query, {"mart_readmission_kpis", "mart_readmission_overall"})


def test_query_connection_is_read_only_and_separate(monkeypatch):
    from app.agent import nl2sql
    connection = MagicMock()
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    settings = SimpleNamespace(nl2sql_schema="analytics",
                               query_database_connection_kwargs=lambda: {"user": "healthcare_query"})
    calls = []
    monkeypatch.setattr(nl2sql.psycopg, "connect", lambda **kw: calls.append(kw) or connection)
    with nl2sql.query_cursor(settings):
        pass
    assert calls == [{"user": "healthcare_query"}]
    statements = [call.args[0] for call in cursor.execute.call_args_list]
    assert statements[:2] == ["SET TRANSACTION READ ONLY", "SET LOCAL ROLE healthcare_nl2sql_reader"]
    assert "statement_timeout" in statements[2]


def test_disabled_query_does_not_open_a_connection(monkeypatch):
    from app.agent import nl2sql
    monkeypatch.setattr(nl2sql, "get_settings", lambda: SimpleNamespace(enable_nl2sql=False))
    monkeypatch.setattr(nl2sql.psycopg, "connect", lambda **kw: pytest.fail("Unexpected connection"))
    with pytest.raises(RuntimeError, match="disabled"):
        nl2sql.run_nl2sql("question")


def test_inference_slot_rejects_overlap_and_releases_after_failure():
    from fastapi import HTTPException
    from app.security import inference_slot
    with pytest.raises(ValueError):
        with inference_slot():
            with pytest.raises(HTTPException) as caught:
                with inference_slot():
                    pass
            assert caught.value.status_code == 429
            raise ValueError("simulated failure")
    with inference_slot():
        pass
