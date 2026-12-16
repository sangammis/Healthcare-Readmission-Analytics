"""Manual Airflow DAG for data validation, warehouse refresh and model benchmark."""
from datetime import timedelta
import os

import pendulum
from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT = "/opt/airflow/project"
DBT_PROFILES = f"{PROJECT}/airflow/dbt_profiles"

PIPELINE_ENV = {
    "PYTHONPATH": PROJECT,
    "DB_HOST": "postgres",
    "DB_PORT": "5432",
    "DB_NAME": "healthcare",
    "DB_USER": "healthcare_app",
    "DB_PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
    "DBT_HOST": "postgres",
    "DBT_PORT": "5432",
    "DBT_DBNAME": "healthcare",
    "DBT_USER": "healthcare_app",
    "DBT_PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
    "DBT_SCHEMA": "analytics",
    "DBT_PROFILES_DIR": DBT_PROFILES,
}

with DAG(
    dag_id="healthcare_readmission_refresh",
    description=(
        "Validate the source dataset, reload raw PostgreSQL data, run dbt "
        "models/tests and benchmark patient-grouped ML candidates."
    ),
    start_date=pendulum.datetime(2026, 1, 1, tz="UTC"),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={
        "owner": "healthcare-analytics",
        "retries": 1,
        "retry_delay": timedelta(minutes=5),
    },
    tags=["healthcare", "readmission", "data-quality", "dbt", "ml"],
) as dag:
    validate_source = BashOperator(
        task_id="validate_source_dataset",
        bash_command=(
            f"cd {PROJECT} && python scripts/validate_data.py "
            "--input data/raw/diabetes_130_raw.csv "
            "--output reports/data_validation.json"
        ),
        env=PIPELINE_ENV,
        append_env=True,
    )

    reload_raw = BashOperator(
        task_id="reload_raw_postgres_table",
        bash_command=(
            f"cd {PROJECT} && python scripts/load_raw_to_postgres.py "
            "--input data/raw/diabetes_130_raw.csv "
            "--table raw_diabetes_encounters --replace"
        ),
        env=PIPELINE_ENV,
        append_env=True,
    )

    dbt_run = BashOperator(
        task_id="dbt_run",
        bash_command=(
            f"cd {PROJECT} && dbt run --project-dir dbt "
            f"--profiles-dir {DBT_PROFILES}"
        ),
        env=PIPELINE_ENV,
        append_env=True,
    )

    dbt_test = BashOperator(
        task_id="dbt_test",
        bash_command=(
            f"cd {PROJECT} && dbt test --project-dir dbt "
            f"--profiles-dir {DBT_PROFILES}"
        ),
        env=PIPELINE_ENV,
        append_env=True,
    )

    benchmark_models = BashOperator(
        task_id="patient_grouped_model_benchmark",
        bash_command=(
            f"cd {PROJECT} && python src/model_benchmark.py "
            "--input data/raw/diabetes_130_raw.csv "
            "--output reports/model_benchmark.json "
            "--model-output reports/best_readmission_model.joblib"
        ),
        env=PIPELINE_ENV,
        append_env=True,
    )

    validate_source >> reload_raw >> dbt_run >> dbt_test >> benchmark_models
