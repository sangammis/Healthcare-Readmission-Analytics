# Local platform architecture

The Healthcare Readmission Analytics platform is a retrospective research system running on Docker Compose. PostgreSQL, FastAPI and Streamlit form the core application. Airflow and Ollama use existing Compose profiles to run warehouse and AI workloads when needed.

## Data lineage and runtime boundaries

| Component | Responsibility |
| --- | --- |
| Source CSV | UCI dataset; 101,766 encounters and 50 source columns |
| Raw loader | Validates headers, source checksum and row counts; loads a transactionally validated candidate and publishes to `raw.raw_diabetes_encounters` |
| dbt | Staging view in `analytics_staging`; six published aggregate marts in `analytics` |
| Airflow | Manual warehouse DAG: validation → raw reload → isolated dbt build → production run → production tests |
| Model benchmark | Separate manual training workflow with run-specific candidate artifacts and reports; no automatic promotion |
| FastAPI | Authenticated dashboard, prediction, explanation, knowledge and SQL query endpoints; liveness and database readiness |
| Streamlit | Role-aware dashboard, natural-language analytics, knowledge assistant and batch prediction UI |
| pgvector | Stores approved document chunks and 384-dimensional embedding vectors |
| Ollama | Local Qwen 2.5 3B inference, used by the AI workflows when enabled |

The isolated dbt namespace is used before production publication. The source table's identity is retained during replacement, and legacy raw tables remain outside the current pipeline. The overall mart aggregates raw and staging directly; subgroup outputs suppress small groups rather than serving as a source for global totals.

## Data and model separation

The serving API loads a reviewed XGBoost pipeline from a read-only artifact mount. Training candidates write only to separate run-specific locations. The warehouse refresh does not train or promote a model. The benchmark uses patient-grouped partitions and fits preprocessing on training data only. The serving contract excludes identifiers and outcome columns. TreeSHAP explanations for the selected record describe contributions to the model margin.

## Database access boundaries

| Database identity | Purpose |
| --- | --- |
| `healthcare_raw_owner` | Non-login owner of the raw schema |
| `healthcare_loader` | Raw landing and transactional publication |
| `healthcare_dbt` | Raw read access; staging, validation and mart management |
| `healthcare_api` | Read access to six production marts and required account/knowledge fields; no raw or staging access |
| `healthcare_query` | Distinct login for NL-to-SQL; assumes the non-login reader within the query transaction |
| `healthcare_nl2sql_reader` | Select access to exactly five allowlisted aggregate marts; no overall or raw access |
| `healthcare_app` | Privileged operator and existing Airflow metadata identity; not used by runtime API or query services |

NL-to-SQL validates schema-qualified physical tables and allowed SQL constructs before execution. The restricted query connection uses a read-only transaction and a five-second statement timeout, and the response is bounded to 500 rows. The overall mart is not in the reader allowlist.

## API and local service security

- The API validates HS256 JWT signatures, required issuer, audience and expiry claims, and account status. Viewers may access the dashboard and enabled knowledge assistant; analysts and admins may also submit predictions and queries.
- The API runs non-root, reads file-backed credentials, bounds request bodies to 2 MiB and applies process-local login throttling. The UI receives no database credentials.
- Health endpoints return status only. Readiness checks the restricted database identity and required relations. Interactive API documentation and the OpenAPI endpoint are disabled.
- Host ports default to loopback. Do not expose the prototype publicly. The validated environment is local only; LAN deployment has not been validated.
- RAG uses offline embedding initialization and request-local citation IDs mapped to retrieved excerpts. It rejects invalid grounded responses and returns a fixed abstention for insufficient evidence. Source membership does not prove factual entailment.

## Resource and research constraints

The validated hardware is an 8 GB MacBook Air with CPU inference. Keep heavy workloads separate: the warehouse uses one dbt thread, candidate training is manual, and the API serializes local inference. The local model has a 3 GiB container memory ceiling. Cold initialization and full-context generation may be slow; model-presence checks alone do not demonstrate inference readiness or multi-user capacity.

The project uses a dataset-defined early readmission label, uncalibrated scores and retrospective results. It is not a clinical decision system. Small-group suppression is not a formal privacy guarantee. Do not ingest real patient records or protected health information.

## Repository layout

```text
airflow/       DAGs, dbt profiles
app/           API, Streamlit, authentication, AI and prediction services
data/raw/      UCI source CSV
dbt/           warehouse models, macros and tests
docker/        PostgreSQL initialization
docs/          architecture, methodology and operational guides
evaluation/    AI evaluation cases
notebooks/     exploratory analysis
powerbi/       Power BI report and historical screenshots
scripts/       validation, loading, ingestion and operational tools
sql/           SQL assets, migrations, privileges and preflight checks
src/           analysis and ML pipeline
tests/         automated regression tests
```

## Related guides

- [Local setup and operations](setup.md)
- [Data engineering and reconciliation](data_engineering.md)
- [Airflow orchestration](airflow.md)
- [Dashboard definitions](dashboard.md)
- [Model benchmark](model_benchmark.md)
- [Local LLM workflows](llm_rag.md)
- [API security](api_security.md) and [warehouse roles](warehouse_roles.md)
- [Data contract](data_contract.md) and [dataset provenance](dataset_provenance.md)
