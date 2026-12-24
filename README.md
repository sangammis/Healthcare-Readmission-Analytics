# Healthcare Readmission Analytics

A retrospective healthcare analytics and AI platform built incrementally on the
existing Diabetes 130-US Hospitals dataset project. The original exploratory
notebook, SQL assets, raw dataset, Power BI dashboard and screenshots are
preserved.

> **Research limitation:** the source label is dataset-defined. Exact subsequent
> readmission timestamps are not available to independently verify a strict
> 30-day outcome. The current target is the dataset-defined early-readmission
> outcome, not a verified 30-day prediction. This is not a clinical decision
> system.

## Data foundation and target contract

- Prediction point: at discharge.
- `<30` maps to 1; `>30` and `NO` map to 0.
- Missing/unknown labels are excluded and reported.
- `patient_nbr` is used only for grouped partitioning; both identifiers are
  excluded from model features.
- Imputation and encoding are fitted on training data only.
- See [data contract](docs/data_contract.md), [dataset provenance and attribution](docs/dataset_provenance.md), and [Phase 1 audit](docs/phase_1_audit.md).

Validate the source data and run unit tests:

```bash
python -m pip install -r requirements.txt
python scripts/validate_data.py
python -m pytest -q
```

The validator returns a non-zero exit status for blocking issues such as
missing required columns, duplicate or missing identifiers, and invalid
numeric count ranges. Missing or unknown outcomes are reported for exclusion.

## Platform architecture

The local-first platform connects PostgreSQL with pgvector, dbt, Airflow,
FastAPI and Streamlit. XGBoost supplies the serving prediction pipeline and
TreeSHAP provides per-record explanations where supported. Ollama powers the
optional local RAG and guarded NL-to-SQL workflows.

The warehouse loads the source CSV into `raw.raw_diabetes_encounters`.
dbt builds `analytics_staging` and six `analytics` aggregate marts. Airflow
validates an isolated build before production publication. The authenticated
dashboard reads published aggregates only. The overall mart supplies KPI cards;
five subgroup marts are eligible for NL-to-SQL. Candidate model training is a
separate manual DAG and never promotes a model automatically.

FastAPI uses the restricted `healthcare_api` identity. Ingestion and dbt use
separate identities; the optional query login assumes the non-login
`healthcare_nl2sql_reader` in a read-only transaction. Admins and analysts
can use prediction and query endpoints; viewers have dashboard access.
Airflow metadata still uses the privileged application identity. See
[API security](docs/api_security.md) and [warehouse roles](docs/warehouse_roles.md).

## Local operations

Read the [closure and operations guide](docs/project_closure.md) before starting
services. It covers private credentials, approved provisioning, startup,
optional NL-to-SQL, shutdown, recovery and acceptance checks. Commands that
change runtime or database state require operator approval.

For an already provisioned installation with private secret paths and required
Compose settings configured in the launch shell, start the core services with

```bash
docker compose up -d postgres api ui
docker compose ps
```

The UI is at http://127.0.0.1:8501 and API readiness at
http://127.0.0.1:8000/health/ready. API documentation routes are disabled.
Airflow and Ollama are opt-in profiles. Bindings default to loopback.
Do not expose services directly to the public internet.

## Documentation

- [Architecture](docs/architecture.md) and [data contract](docs/data_contract.md)
- [Data engineering](docs/data_engineering.md) and [Airflow](docs/airflow.md)
- [Dashboard definitions and suppression](docs/dashboard.md)
- [API security](docs/api_security.md) and [warehouse identities](docs/warehouse_roles.md)
- [Local LLM, RAG and NL-to-SQL](docs/llm_rag.md)
- [Model benchmarking and explainability](docs/model_benchmark.md)
- [Dataset provenance and attribution](docs/dataset_provenance.md)

For local development, use the existing configured environment and run
`python -m pytest -q`. Tests do not replace live permission and integration
checks. Model candidates require independent validation and explicit promotion.

## Optional AWS deployment

AWS is not needed for local development. Terraform under
`infra/aws/terraform` provisions ECS Fargate, RDS PostgreSQL, S3, IAM,
Secrets Manager, ALB, ECR and CloudWatch. GitHub Actions deployment is manual
and requires explicit AWS configuration.

Read [AWS deployment and rollback](docs/cloud_deployment.md) and
[cost controls](docs/costs.md) before creating resources. No AWS resources are
created automatically by this repository.

## Preserved Power BI assets

The existing Power BI dashboard and screenshots remain under `powerbi/`.
