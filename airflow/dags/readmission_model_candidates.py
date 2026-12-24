"""Manually train an isolated candidate. Promotion is a separate approved action."""
from datetime import timedelta

import pendulum
from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT = "/opt/airflow/project"
PYTHON = "/opt/airflow/venvs/pipeline/bin/python"

with DAG(
    dag_id="healthcare_readmission_model_candidates",
    description="Train a candidate without changing the serving model.",
    start_date=pendulum.datetime(2026, 1, 1, tz="UTC"),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "healthcare-analytics", "retries": 0,
                  "retry_delay": timedelta(minutes=5)},
    tags=["healthcare", "ml", "candidate"],
) as dag:
    benchmark = BashOperator(
        task_id="benchmark_candidate",
        bash_command=(
            f"cd {PROJECT} && {PYTHON} scripts/run_model_candidate.py "
            "--run-id {{ dag_run.id }}-{{ ti.try_number }} "
            f"--output-root {PROJECT}/model_candidates "
            "--input data/raw/diabetes_130_raw.csv"
        ),
        env={"PYTHONPATH": PROJECT},
        append_env=True,
    )
