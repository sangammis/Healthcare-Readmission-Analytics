# Platform architecture

## Environment parity

The same container images run locally and on ECS. Runtime differences are
injected through environment variables; application modules do not branch on
deployment-specific filesystem paths. Local Compose uses pgvector-enabled
PostgreSQL and optional Ollama. AWS uses RDS PostgreSQL, Secrets Manager, S3
and CloudWatch.

## Runtime components

- Streamlit: analyst-facing UI shell.
- FastAPI: service boundary, health checks and API documentation.
- PostgreSQL + pgvector: relational metadata and vector retrieval foundation.
- dbt Core: staging transformations in `analytics_staging` and curated aggregate marts in `analytics`.
- Airflow: optional manual orchestration of validation, raw load, dbt and ML benchmark.
- Ollama: optional local inference service; not required for API startup.
- S3: cloud object storage for approved datasets, models and knowledge assets.
- ECS Fargate: managed container runtime.
- ALB: HTTP routing to UI/API.
- IAM: execution role, task role and OIDC deployment role separation.
- CloudWatch: container logs and service telemetry.

## Security principles

- RDS is private and encrypted at rest; only the app security group can reach it.
- AWS database connections require TLS.
- No AWS keys or database passwords in source code, images or GitHub.
- S3 blocks public access and uses server-side encryption/versioning.
- Container images run as non-root users.
- Health endpoints expose status only; readiness does not leak database errors.
- Do not log request bodies, credentials, patient identifiers or clinical data.
- This starter is not a compliance certification or production clinical
  deployment. HTTPS, custom domain, WAF, private ECS networking, threat review,
  IAM boundary review and healthcare privacy/security assessment remain
  prerequisites for sensitive production data.
