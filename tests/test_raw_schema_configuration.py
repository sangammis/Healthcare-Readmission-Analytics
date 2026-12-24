"""Check raw schema bootstrap and configuration without a database."""
import ast
from pathlib import Path
import re

import yaml


ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = ROOT / "docker/postgres/init/005_raw_schema.sql"


def bootstrap_schema_name():
    # Accept only the idempotent schema statement and SQL line comments.
    statement = re.sub(r"--[^\n]*", "", BOOTSTRAP.read_text()).strip()
    match = re.fullmatch(
        r"CREATE\s+SCHEMA\s+IF\s+NOT\s+EXISTS\s+([a-z_][a-z0-9_]*)\s*;",
        statement,
        flags=re.IGNORECASE,
    )
    assert match, "Bootstrap must contain only CREATE SCHEMA IF NOT EXISTS"
    return match.group(1)


def loader_defaults():
    tree = ast.parse((ROOT / "scripts/load_raw_to_postgres.py").read_text())
    defaults = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr != "add_argument" or not node.args:
            continue
        if not isinstance(node.args[0], ast.Constant):
            continue
        for keyword in node.keywords:
            if keyword.arg == "default":
                defaults[node.args[0].value] = ast.literal_eval(keyword.value)
    return defaults


def test_fresh_install_mounts_bootstrap_directory():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    mounts = compose["services"]["postgres"]["volumes"]
    assert "./docker/postgres/init:/docker-entrypoint-initdb.d:ro" in mounts
    assert bootstrap_schema_name() == "raw"


def test_repeated_provisioning_contract_preserves_existing_schema():
    # Model IF NOT EXISTS semantics without executing SQL.
    name = bootstrap_schema_name()
    schemas = {}
    schemas.setdefault(name, {})
    schemas[name]["existing_table"] = "preserved"
    schemas.setdefault(bootstrap_schema_name(), {})
    assert schemas == {name: {"existing_table": "preserved"}}


def test_loader_dbt_and_dag_target_same_raw_table():
    defaults = loader_defaults()
    source = yaml.safe_load(
        (ROOT / "dbt/models/staging/sources.yml").read_text()
    )["sources"][0]
    assert defaults["--schema"] == bootstrap_schema_name()
    assert source["schema"] == "{{ var('raw_source_schema', 'raw') }}"
    assert source["tables"][0]["identifier"] == (
        "{{ var('raw_source_table', 'raw_diabetes_encounters') }}"
    )
    assert defaults["--table"] == source["tables"][0]["name"]

    dag = ast.parse((ROOT / "airflow/dags/readmission_pipeline.py").read_text())
    reload = next(
        node.value for node in ast.walk(dag)
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "reload_raw"
                for target in node.targets)
    )
    command = "".join(
        node.value for node in ast.walk(reload)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    )
    assert f"--schema {defaults['--schema']}" in command
    assert f"--table {defaults['--table']}" in command
