"""Local DAG structure, candidate isolation and dbt namespace tests."""
import json
import re
import runpy
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import jinja2
import pytest

from scripts import run_model_candidate
from src import model_benchmark

ROOT = Path(__file__).resolve().parents[1]


def load_dag(path, monkeypatch):
    edges, tasks = [], {}

    class DAG:
        def __init__(self, **kwargs):
            self.options = kwargs
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    class BashOperator:
        def __init__(self, task_id, **kwargs):
            self.task_id, self.options = task_id, kwargs
            tasks[task_id] = self
        def __rshift__(self, other):
            edges.append((self.task_id, other.task_id))
            return other

    airflow = ModuleType("airflow")
    airflow.DAG = DAG
    bash = ModuleType("airflow.operators.bash")
    bash.BashOperator = BashOperator
    monkeypatch.setitem(sys.modules, "airflow", airflow)
    monkeypatch.setitem(sys.modules, "airflow.operators", ModuleType("airflow.operators"))
    monkeypatch.setitem(sys.modules, "airflow.operators.bash", bash)
    pendulum = ModuleType("pendulum")
    pendulum.datetime = lambda *a, **kw: None
    monkeypatch.setitem(sys.modules, "pendulum", pendulum)
    scope = runpy.run_path(str(ROOT / path))
    return scope["dag"].options, tasks, edges


def test_warehouse_dag_ends_at_production_quality_checks(monkeypatch):
    options, tasks, edges = load_dag("airflow/dags/readmission_pipeline.py", monkeypatch)
    assert options["dag_id"] == "healthcare_readmission_refresh"
    assert options["schedule"] is None
    assert edges == list(zip(
        ["validate_source_dataset", "reload_raw_postgres_table", "validate_dbt_candidate", "dbt_run"],
        ["reload_raw_postgres_table", "validate_dbt_candidate", "dbt_run", "dbt_test"],
    ))
    commands = " ".join(t.options["bash_command"] for t in tasks.values())
    assert "model_benchmark" not in commands and "model_candidate" not in commands
    assert "--validation-report" in commands and "validation_namespace" in commands


def test_candidate_dag_is_manual_and_separate(monkeypatch):
    options, tasks, edges = load_dag("airflow/dags/readmission_model_candidates.py", monkeypatch)
    assert options["dag_id"] == "healthcare_readmission_model_candidates"
    assert options["schedule"] is None and not edges
    command = tasks["benchmark_candidate"].options["bash_command"]
    assert "run_model_candidate.py" in command
    assert "model_candidates" in command and "best_readmission_model" not in command


def test_candidate_never_overwrites_existing_or_serving_artifact(tmp_path, monkeypatch):
    active = tmp_path / "reports/best_readmission_model.joblib"
    active.parent.mkdir()
    active.write_bytes(b"serving")
    monkeypatch.setattr(model_benchmark, "PROJECT_ROOT", tmp_path)
    with pytest.raises(ValueError, match="serving artifact"):
        model_benchmark.run_benchmark("unused", tmp_path / "report.json", active)
    def fake_benchmark(source, report, model, *, track):
        assert track is False
        model.write_bytes(b"candidate")
        report.write_text('{"selected_model":"test"}')
        return {"selected_model": "test"}
    monkeypatch.setattr(run_model_candidate, "run_benchmark", fake_benchmark)
    root = tmp_path / "candidates"
    path = run_model_candidate.run_candidate("unused", root, "run_1")
    assert json.loads((path / "candidate_manifest.json").read_text())["promotion_status"] == "not_promoted"
    with pytest.raises(FileExistsError):
        run_model_candidate.run_candidate("unused", root, "run_1")
    assert active.read_bytes() == b"serving"


def test_serving_mount_is_read_only():
    import yaml
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    volumes = compose["services"]["airflow-scheduler"]["volumes"]
    assert "./reports:/opt/airflow/project/reports:ro" in volumes
    assert "model_candidates:/opt/airflow/project/model_candidates" in volumes


def render_schema(namespace="", **variables):
    variables["validation_namespace"] = namespace
    def fail(message):
        raise ValueError(message)
    env = jinja2.Environment()
    env.globals.update(var=lambda key, default=None: variables.get(key, default),
                       modules=SimpleNamespace(re=re),
                       exceptions=SimpleNamespace(raise_compiler_error=fail),
                       target=SimpleNamespace(schema="analytics"))
    module = env.from_string((ROOT / "dbt/macros/generate_schema_name.sql").read_text()).module
    return module.generate_schema_name("analytics_staging", None).strip()


def test_validation_namespaces_do_not_resolve_to_production():
    assert render_schema() == "analytics_staging"
    assert render_schema("wh_123", raw_source_schema="raw",
                         raw_source_table="raw_diabetes_encounters") == (
        "validation_wh_123_analytics_staging"
    )
    with pytest.raises(ValueError):
        render_schema("wh_123")
    with pytest.raises(ValueError):
        render_schema("../analytics", raw_source_schema="raw", raw_source_table="table")
    with pytest.raises(ValueError):
        render_schema("wh_123", raw_source_schema="raw;bad", raw_source_table="table")
