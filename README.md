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

## Existing data foundation

- Prediction point: at discharge.
- `<30` maps to 1; `>30` and `NO` map to 0.
- Missing/unknown labels are excluded and reported.
- `patient_nbr` is used only for grouped partitioning; both identifiers are
  excluded from model features.
- See [data contract](docs/data_contract.md) and [Phase 1 audit](docs/phase_1_audit.md).

Run validation and tests:

```bash
python -m pip install -r requirements.txt
python scripts/validate_data.py
python -m pytest -q
```

## Local platform (default; no AWS required)

Requirements: Docker Desktop / Docker Engine with Compose.

```bash
cp .env.example .env
# Edit .env: set a unique POSTGRES_PASSWORD and a random JWT_SECRET.
docker compose up --build -d
docker compose ps
```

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
60 minutes. The API checks that the user is still active and that the role has
not changed. The current UI is a platform shell; analytics and agent workflows
are being added in separate implementation slices.

## Application architecture

- FastAPI service and Streamlit UI share the same environment-based settings.
- Dockerfiles use a lean runtime dependency file; the analytics environment
  remains in requirements.txt.
- PostgreSQL + pgvector is used locally; S3 is optional and disabled unless
  configured.
- Local Ollama is an optional Compose profile; AWS deployment does not require
  a paid hosted model API.
- Container images run as non-root users and include health probes.

See [architecture](docs/architecture.md).

## Optional AWS deployment

AWS is a separate deployment configuration and is not needed for local work.
Terraform under `infra/aws/terraform` provisions ECS Fargate, RDS PostgreSQL,
S3, IAM roles, Secrets Manager, ALB, ECR and CloudWatch. GitHub Actions deploys
only when the manual workflow is explicitly run.

Read [AWS deployment and rollback](docs/cloud_deployment.md) and
[cost controls](docs/costs.md) before creating resources. No AWS resources are
created automatically by this repository.

## Preserved Power BI assets

The existing Power BI dashboard and screenshots remain under `powerbi/`.
