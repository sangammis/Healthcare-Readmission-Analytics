"""Manual warehouse refresh with isolated validation before production builds."""
from datetime import timedelta

import pendulum
from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT = "/opt/airflow/project"
DBT_PROFILES = f"{PROJECT}/airflow/dbt_profiles"
PIPELINE_PYTHON = "/opt/airflow/venvs/pipeline/bin/python"
PIPELINE_ENV = {"PYTHONPATH": PROJECT}
RUN_REPORTS = f"{PROJECT}/warehouse_runs/{{{{ dag_run.id }}}}"
DBT_BASE = (
    f"cd {PROJECT} && {PIPELINE_PYTHON} scripts/run_warehouse_task.py dbt "
    "--log-path /tmp/dbt-logs-{{ dag_run.id }}"
)
DBT_ARGS = f"--project-dir dbt --profiles-dir {DBT_PROFILES}"
VALIDATION_VARS = (
    """'{"validation_namespace":"wh_approved","raw_source_schema":"raw", """
    """"raw_source_table":"raw_diabetes_encounters"}'"""
)


def task(task_id, command):
    return BashOperator(
        task_id=task_id, bash_command=command, env=PIPELINE_ENV, append_env=True,
    )


with DAG(
    dag_id="healthcare_readmission_refresh",
    description="Validate and publish raw and dbt warehouse data.",
    start_date=pendulum.datetime(2026, 1, 1, tz="UTC"),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "healthcare-analytics", "retries": 1,
                  "retry_delay": timedelta(minutes=5)},
    tags=["healthcare", "data-quality", "dbt"],
) as dag:
    validate_source = task(
        "validate_source_dataset",
        f"mkdir -p {RUN_REPORTS} && cd {PROJECT} && {PIPELINE_PYTHON} "
        "scripts/validate_data.py --input data/raw/diabetes_130_raw.csv "
        f"--output {RUN_REPORTS}/source_validation.json",
    )
    reload_raw = task(
        "reload_raw_postgres_table",
        f"cd {PROJECT} && {PIPELINE_PYTHON} scripts/run_warehouse_task.py loader "
        "--input data/raw/diabetes_130_raw.csv --schema raw "
        "--table raw_diabetes_encounters --replace "
        f"--validation-report {RUN_REPORTS}/source_validation.json "
        f"--receipt {RUN_REPORTS}/load_{{{{ ti.try_number }}}}.json",
    )
    validate_dbt = task(
        "validate_dbt_candidate",
        f"{DBT_BASE} build {DBT_ARGS} --target-path /tmp/dbt-candidate-{{{{ dag_run.id }}}} "
        f"--vars {VALIDATION_VARS}",
    )
    dbt_run = task(
        "dbt_run",
        f"{DBT_BASE} run {DBT_ARGS} --target-path /tmp/dbt-prod-{{{{ dag_run.id }}}}",
    )
    dbt_test = task(
        "dbt_test",
        f"{DBT_BASE} test {DBT_ARGS} --target-path /tmp/dbt-prod-{{{{ dag_run.id }}}}",
    )
    validate_source >> reload_raw >> validate_dbt >> dbt_run >> dbt_test
