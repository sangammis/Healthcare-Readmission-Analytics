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

## Local platform (default; no AWS required)

Requirements: Docker Desktop / Docker Engine with Compose.

```bash
cp .env.example .env
# Set a unique POSTGRES_PASSWORD and a random JWT_SECRET in .env.
docker compose up --build -d
docker compose ps
docker compose exec api python scripts/apply_migrations.py
```

Run the migration command even when using an existing PostgreSQL volume; it
creates the version ledger and applies any platform migrations not already
recorded.

- Streamlit UI: http://localhost:8501 (also reachable by trusted devices on
  the same private Wi-Fi network; do not port-forward it to the public internet).
- FastAPI docs: http://localhost:8000/docs
- PostgreSQL: localhost:5432 (bound to loopback only).
- pgvector is enabled by the Postgres init scripts.
- Ollama is optional: `docker compose --profile llm up -d ollama`.

Create the first admin user:

```bash
docker compose exec api python scripts/create_user.py --username admin --role admin
```

The command prompts for a password (minimum 12 characters). Additional users
can be created with roles `analyst` or `viewer`. JWT sessions expire after
60 minutes and active-user/role changes invalidate old tokens.

## Data engineering workflow

Start PostgreSQL and the API, then load the source CSV:

```bash
docker compose up --build -d postgres api
docker compose exec api python scripts/load_raw_to_postgres.py
```

The loader preserves source fields as text. It refuses to truncate a populated
raw table unless you explicitly pass `--replace`.

Configure dbt using [dbt/profiles.yml.example](dbt/profiles.yml.example),
then run:

```bash
pip install -r requirements-data.txt
dbt debug --project-dir dbt --profiles-dir ~/.dbt
dbt run --project-dir dbt --profiles-dir ~/.dbt
dbt test --project-dir dbt --profiles-dir ~/.dbt
```

The default NL-to-SQL allowlist contains only curated aggregate marts in
`analytics`; patient-level staging views live separately in
`analytics_staging` and are not accessible to the agent.
After the models are built, set `ENABLE_NL2SQL=true` in `.env`, start Ollama,
pull the configured model and restart the API:

```bash
docker compose --profile llm up -d ollama
docker compose exec ollama ollama pull qwen2.5:3b
docker compose up -d --build api ui
```

The Streamlit **Ask analytics** tab sends questions through the LangGraph
workflow. The workflow discovers only allowlisted schema metadata, generates
SQL, validates it with SQLGlot, then executes it in a read-only transaction
with a statement timeout and row cap. Only admin and analyst roles can run
analytics queries.

## Local RAG workflow

RAG is optional because Sentence Transformers/PyTorch increase image size and
local memory use. Set `INSTALL_AI=true` and `ENABLE_RAG=true` in `.env`, then
rebuild the API:

```bash
docker compose --profile llm up -d ollama
docker compose exec ollama ollama pull qwen2.5:3b
docker compose up -d --build api
docker compose exec api python scripts/apply_migrations.py
docker compose exec api python scripts/ingest_knowledge.py docs/approved/example-policy.md
```

Only ingest documents you are authorized to use. The default embedding model
is 384-dimensional and must match the pgvector schema. The Streamlit
**Knowledge assistant** tab returns answers with retrieved source/chunk
citations. See [LLM and RAG guide](docs/llm_rag.md).

## Machine-learning benchmark and explanations

Install optional ML dependencies and run the 11-model patient-grouped
benchmark:

```bash
pip install -r requirements-ml.txt
python src/model_benchmark.py
python src/explain_model.py
```

Candidates are selected on validation PR-AUC; only the selected candidate is
evaluated on the held-out test set. The selected pipeline and its required feature contract are saved under
`reports/`. To enable optional batch inference in FastAPI, set
`INSTALL_MODEL_SERVING=true` and `PREDICTION_ENABLED=true` in `.env`, then
rebuild the API. The Streamlit **Batch predictions** tab accepts CSV batches
of up to 500 rows. Identifier and outcome columns are removed before scoring.
The SHAP script generates a descriptive feature-attribution summary. See
[model benchmark guide](docs/model_benchmark.md).

## Optional Airflow orchestration

An optional Airflow profile provides a manually triggered pipeline:
source validation → raw PostgreSQL reload → dbt run → dbt tests → 11-model
patient-grouped benchmark. It is not started by default:

```bash
docker compose --profile orchestration build airflow-init
docker compose --profile orchestration run --rm airflow-init
docker compose --profile orchestration up -d airflow-webserver airflow-scheduler
```

Configure the Airflow secrets in `.env` first. Open http://localhost:8080 and
trigger `healthcare_readmission_refresh`. The DAG reloads the raw table with
an explicit replace operation and is manual-only. See
[Airflow orchestration guide](docs/airflow.md).

## Application architecture

- Streamlit: authenticated analyst workspace.
- FastAPI: authentication, RBAC, health checks and agent API endpoints.
- PostgreSQL + pgvector: relational data, knowledge chunks and vector search.
- dbt Core: staging transformations and KPI mart.
- LangGraph + SQLGlot: bounded, guarded NL-to-SQL orchestration.
- Ollama + Sentence Transformers: optional local inference and embeddings.
- MLflow and SHAP: optional experiment tracking and model explanation.
- Docker Compose: local development; AWS is a separate optional configuration.

See [architecture](docs/architecture.md).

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
