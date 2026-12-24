"""Static provisioning and isolated subprocess environment regression tests."""
from pathlib import Path
import io
import sys

import pytest
import yaml

from scripts import run_warehouse_task as runner

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def secrets(tmp_path):
    (tmp_path / "healthcare_loader_password").write_text("loader-test-secret\n")
    (tmp_path / "healthcare_dbt_password").write_text("dbt-test-secret\n")
    return tmp_path


@pytest.mark.parametrize("kind,user,key,secret", [
    ("loader", "healthcare_loader", "DB_PASSWORD", "loader-test-secret"),
    ("dbt", "healthcare_dbt", "DBT_ENV_SECRET_PASSWORD", "dbt-test-secret"),
])
def test_child_uses_only_its_dedicated_identity(secrets, kind, user, key, secret):
    env, password = runner.task_environment(kind, {
        "PATH": "/bin", "DB_USER": "healthcare_app", "DATABASE_URL": "admin-url",
        "POSTGRES_PASSWORD": "admin-password", "AIRFLOW__DATABASE__SQL_ALCHEMY_CONN": "admin-dsn",
        "DB_PASSWORD": "wrong-password", "DBT_USER": "healthcare_app",
    }, secrets)
    assert env["DB_USER" if kind == "loader" else "DBT_USER"] == user
    assert env[key] == password == secret
    assert env["DATABASE_URL"] == ""
    assert "POSTGRES_PASSWORD" not in env and not any(k.startswith("AIRFLOW") for k in env)
    assert ("DBT_ENV_SECRET_PASSWORD" not in env if kind == "loader" else "DB_PASSWORD" not in env)


def test_missing_or_malformed_secret_fails_closed(tmp_path):
    with pytest.raises(FileNotFoundError):
        runner.task_environment("loader", {}, tmp_path)
    (tmp_path / "healthcare_loader_password").write_text("bad\nsecret")
    with pytest.raises(ValueError):
        runner.task_environment("loader", {}, tmp_path)


def test_child_output_is_redacted(secrets, monkeypatch, capsys):
    class Process:
        def __init__(self, command, **kwargs):
            assert "loader-test-secret" not in str(command)
            self.stdout = io.StringIO("error loader-test-secret\n")
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def wait(self):
            return 1
    monkeypatch.setattr(runner, "task_environment",
                        lambda kind: runner_task_environment(kind, secrets))
    monkeypatch.setattr(runner.subprocess, "Popen", Process)
    monkeypatch.setattr(sys, "argv", ["runner", "loader", "--help"])
    assert runner.main() == 1
    assert capsys.readouterr().out == "error ***\n"


def runner_task_environment(kind, secrets):
    # The monkeypatched entry point calls the original implementation through
    # an independently loaded module to avoid accidentally invoking itself.
    import importlib.util
    spec = importlib.util.spec_from_file_location("original_warehouse_runner", ROOT / "scripts/run_warehouse_task.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.task_environment(kind, {}, secrets)


def test_compose_secret_scope_and_report_paths():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    scheduler = compose["services"]["airflow-scheduler"]
    assert set(scheduler["secrets"]) == {"healthcare_loader_password", "healthcare_dbt_password"}
    assert "secrets" not in compose["services"]["airflow-webserver"]
    assert "warehouse_reports:/opt/airflow/project/warehouse_runs" in scheduler["volumes"]
    assert "./reports:/opt/airflow/project/reports:ro" in scheduler["volumes"]
    dag = (ROOT / "airflow/dags/readmission_pipeline.py").read_text()
    assert "warehouse_runs/" in dag and '"validation_namespace":"wh_approved"' in dag
    assert "run_warehouse_task.py loader" in dag and "run_warehouse_task.py dbt" in dag
    assert "DB_PASSWORD" not in dag and "DBT_ENV_SECRET_PASSWORD" not in dag
    profile = (ROOT / "airflow/dbt_profiles/profiles.yml").read_text()
    assert "env_var('DBT_USER')" in profile and "env_var('DBT_ENV_SECRET_PASSWORD')" in profile
    assert "healthcare_app" not in profile


def test_provisioning_is_scoped_and_requires_reviewed_owners():
    roles = (ROOT / "sql/provisioning/001_warehouse_roles.sql").read_text()
    access = (ROOT / "sql/provisioning/002_warehouse_access.sql").read_text()
    assert all(role in roles for role in ("healthcare_raw_owner", "healthcare_loader", "healthcare_dbt"))
    assert "NOSUPERUSER NOCREATEDB NOCREATEROLE" in roles
    assert "pg_auth_members" in roles and "rolcanlogin" in roles
    assert "PASSWORD" not in "\n".join(line for line in roles.upper().splitlines() if not line.lstrip().startswith("--"))
    assert "Unexpected or missing warehouse object" in access
    assert "actual.owner NOT IN ('healthcare_app','healthcare_dbt')" in access
    assert "ALTER %s %I.%I OWNER TO healthcare_dbt" in access
    assert "GRANT CREATE ON DATABASE" not in roles + access
    assert "GRANT healthcare_nl2sql_reader" not in roles + access
    for name in ("analytics_staging',\'stg_diabetes_encounters", "mart_readmission_kpis",
                 "mart_readmission_by_age", "mart_readmission_by_gender",
                 "mart_readmission_by_race", "mart_readmission_by_length_of_stay"):
        assert name in access
