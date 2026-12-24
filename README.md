# Healthcare Readmission Analytics

An end-to-end, local healthcare analytics and AI research platform built on the UCI Diabetes 130-US Hospitals dataset. It combines automated data engineering, interactive analytics, machine learning, explainable predictions and a grounded knowledge assistant in a single Docker Compose application.

The project is designed as a reproducible data analytics portfolio project, using local inference without paid LLM APIs.

> **Research use only:** Early readmission is the dataset-defined outcome, not an independently verified 30-day readmission. The platform is not a clinical decision, diagnosis or treatment system. Do not upload real patient records or protected health information.

## Project at a glance

| Metric | Validated value |
| --- | ---: |
| Total encounters | 101,766 |
| Eligible encounters | 101,766 |
| Early readmission encounters | 11,357 |
| Early readmission rate | 11.16% |
| Average length of stay | 4.40 days |

These are retrospective dataset statistics from the authoritative overall dbt mart, not estimates of a patient's future risk. See [KPI definitions and suppression rules](docs/dashboard.md).

## Features

| Capability | Implementation |
| --- | --- |
| Data ingestion | CSV validation, transactional PostgreSQL loading, source checksum and row-count checks |
| Data transformation | dbt staging, six aggregate marts, data-quality and reconciliation tests |
| Orchestration | Airflow manual warehouse refresh and separate model-candidate workflows |
| Interactive dashboard | Streamlit overview with five KPI cards, age, gender, race and length-of-stay charts, and published admission/discharge indicators |
| Machine learning | Patient-grouped benchmark of 11 classifiers; selected XGBoost pipeline for batch scoring |
| Explainability | TreeSHAP contributions for a selected prediction, on the model's log-odds scale |
| Knowledge assistant (RAG) | Local embeddings, hybrid retrieval in pgvector, structured cited answers and safe abstention |
| Natural-language analytics | Local LLM generates SQL; validation and a restricted read-only database identity constrain execution |
| Access control | JWT authentication, viewer/analyst/admin roles, dedicated database identities, request limits and login throttling |

## Architecture

```mermaid
flowchart TD
    CSV["UCI source CSV"] --> LOAD["Validate and load"]
    LOAD --> RAW["PostgreSQL raw schema"]
    RAW --> STG["dbt staging view"]
    STG --> MARTS["Six aggregate marts"]
    RAW --> MARTS
    AIR["Airflow warehouse DAG"] -. orchestrates .-> LOAD
    AIR -. validates and publishes .-> STG
    AIR -. orchestrates .-> MARTS
    CSV --> BENCH["Separate model-candidate benchmark"]
    BENCH -. reviewed promotion only .-> MODEL["Selected XGBoost artifact"]
    MODEL --> API["FastAPI: authentication and service endpoints"]
    DOC["Approved project documents"] --> VEC["PostgreSQL + pgvector"]
    VEC --> API
    MARTS --> API
    API <-->|Local inference| LLM["Ollama · Qwen 2.5 3B"]
    API <-->|Authenticated requests| UI["Streamlit"]
    UI --> USERS["Viewer · Analyst · Admin"]
```

Warehouse schemas, service boundaries and database permissions are described in [the architecture guide](docs/architecture.md).

### Technology stack

| Layer | Technology |
| --- | --- |
| Language and analysis | Python, pandas, NumPy, SQL, Jupyter |
| Storage and retrieval | PostgreSQL 16, pgvector |
| Transformations and orchestration | dbt Core, Apache Airflow (LocalExecutor) |
| ML and explainability | scikit-learn, XGBoost, SHAP |
| Local AI | Ollama, Qwen 2.5 3B, Sentence Transformers, SQLGlot |
| Application | FastAPI, Uvicorn, Streamlit |
| Business intelligence | Power BI |
| Packaging and testing | Docker Compose, pytest |

## Data and warehouse

The [UCI Diabetes 130-US Hospitals for Years 1999–2008 dataset](https://doi.org/10.24432/C5230J) contains 101,766 encounters and 50 source columns. The loader validates the source, then publishes to `raw.raw_diabetes_encounters`. dbt transforms the data through `analytics_staging` and publishes the following marts in `analytics`:

- `mart_readmission_overall`: authoritative single-row KPI totals.
- `mart_readmission_by_age`, `mart_readmission_by_gender`, `mart_readmission_by_race` and `mart_readmission_by_length_of_stay`: subgroup analytics.
- `mart_readmission_kpis`: published grouped indicators.

Airflow validates an isolated dbt build before production publication. The manual warehouse refresh is separate from model training. Subgroup counts below 30 are suppressed; overall totals and subgroup rates are not calculated from those suppressed groups. Combined totals may reveal suppressed residuals.

The target maps `<30` to positive and `>30` or `NO` to negative. Unknown or missing outcomes are excluded and reported. See the [data contract](docs/data_contract.md) and [data engineering guide](docs/data_engineering.md).

## Model development and serving

The benchmark compares 11 candidate classifiers using patient-grouped train, validation and held-out test partitions. Both identifiers and the original outcome are excluded from the 47 serving features; `patient_nbr` is used for grouping. Preprocessing is fitted on training data only.

Models are selected by validation PR-AUC (average precision), with validation F1 as a tie-break. The decision threshold is tuned on validation data only; only the selected candidate is evaluated on the held-out test partition. Candidate runs never automatically replace the serving artifact.

The validated local deployment uses XGBoost with a decision threshold of approximately **0.558**. The authenticated API scores batches of up to 500 encounters and can explain one selected row using TreeSHAP. Scores are uncalibrated; attributions are associations, not causal or clinical explanations. See [benchmark methodology and evaluation](docs/model_benchmark.md).

## AI-assisted analytics

**Knowledge assistant.** Approved documents are chunked and embedded with `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions). PostgreSQL combines vector similarity and full-text retrieval, and the local Qwen model generates structured responses. The server validates citations against the retrieved chunks. Insufficient evidence returns a fixed abstention rather than an invented answer. Citations establish source membership, not factual entailment.

**Natural-language SQL.** Analyst and admin requests are constrained to five allowlisted aggregate marts, excluding the overall mart and raw records. SQL is independently validated and executed using an isolated query identity in a read-only transaction with a five-second statement timeout and a 500-row result limit.

Example verified locally:

> Which age band has the highest early readmission rate? Show the age band and the rate.

| Age band | Early readmission rate |
| --- | ---: |
| [20-30) | 14.24% |

The underlying group contained 236 early readmission encounters out of 1,657 eligible encounters. Generated SQL and factual claims still require human review. See [RAG and NL-to-SQL](docs/llm_rag.md).

## Access and security

| Workflow | Viewer | Analyst | Admin |
| --- | --- | --- | --- |
| Aggregate dashboard | Yes | Yes | Yes |
| Knowledge assistant, when enabled | Yes | Yes | Yes |
| Batch scoring and explanation, when enabled | No | Yes | Yes |
| Natural-language analytics, when enabled | No | Yes | Yes |

FastAPI uses the restricted `healthcare_api` login; loader and dbt use dedicated identities. NL-to-SQL uses `healthcare_query` and the non-login `healthcare_nl2sql_reader` role. Runtime credentials are file-backed, the API runs non-root, JWT claims are validated, login attempts are rate-limited and request bodies are bounded. Service ports default to loopback, and interactive API documentation is disabled. Airflow metadata still uses the privileged application identity.

See [API security](docs/api_security.md) and [warehouse roles](docs/warehouse_roles.md).

## Run locally

**Prerequisites:** Git, Docker Desktop with Docker Compose, Python 3.11 for local development, and sufficient memory and disk space.

```bash
git clone https://github.com/sangammis/Healthcare-Readmission-Analytics.git
cd Healthcare-Readmission-Analytics
```

**First installation:** Follow the [local setup and operations guide](docs/project_closure.md) to initialize PostgreSQL, provision restricted roles, publish the warehouse, configure file-backed credentials and create a platform account. Use the existing [.env.example](.env.example) as a template; never commit actual secrets. A fresh clone is not a provisioned installation.

**Start an already configured installation:**

```bash
docker compose up -d postgres api ui
docker compose ps
```

| Service | Local address |
| --- | --- |
| Streamlit application | `http://127.0.0.1:8501` |
| API readiness | `http://127.0.0.1:8000/health/ready` |
| API liveness | `http://127.0.0.1:8000/health/live` |
| Airflow web UI (orchestration profile) | `http://127.0.0.1:8080` |

Start the existing Airflow and Ollama profiles only when their workloads are needed. RAG and prediction require corresponding image dependencies, local model/cache or serving artifact, and feature configuration. NL-to-SQL is disabled by default and requires the restricted query login and the documented Compose override. Use the same Compose files for subsequent operations. Detailed commands, initialization, shutdown and backup recovery are in the [operations guide](docs/project_closure.md).

## Validation

The completed local release was validated with **257 automated tests passed, 0 failed, 0 skipped** (four existing dependency/convergence warnings). Offline dbt parsing and Git whitespace checks passed. Live verification included:

- Successful warehouse DAG execution and repeat-load idempotency, with source fingerprints and unchanged KPI results.
- Matching isolated and production marts, including the single-row overall mart.
- Verified database restore, restricted role access, JWT rejection, viewer denial, login throttling and request-size limits.
- Synthetic XGBoost batch scoring and TreeSHAP reconstruction; unchanged serving artifact and source CSV checksums.
- Cited RAG success, unsupported-question abstention and verified natural-language aggregate queries.
- Healthy API, Streamlit and Airflow endpoints.

For supported local development dependencies, install the relevant requirement files and run the suite from the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-ai.txt -r requirements-ml.txt \
  -r requirements-model-serving.txt -r requirements-dbt.txt
python -m pytest -q
```

Some tests require a locally available serving artifact to exercise fitted-model equivalence. The suite includes mocked integration tests; a fresh run is not a substitute for live database and runtime verification.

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

## Exploratory analysis and Power BI

The original Power BI report and exploratory analysis are retained alongside the current platform.

![Original Power BI readmission distribution and admission type analysis](powerbi/Screenshot1.png)

*Historical Power BI exploratory visualization. The source observations are encounters; older chart labels referring to "patients" should not be interpreted as unique-patient counts.*

[Power BI report and original visual assets](powerbi/)

## Limitations and responsible use

- Retrospective dataset from 1999–2008; no exact later readmission timestamps for independent 30-day verification.
- Uncalibrated model scores; no prospective clinical validation or treatment recommendation.
- Small-group suppression does not guarantee privacy when overlapping aggregates are combined.
- Local language models can produce incorrect SQL and inadequately supported answers despite guardrails.
- Validated on an 8 GB MacBook Air with CPU inference. Cold model loading can be slow; avoid simultaneous Airflow, model training and inference workloads. Concurrent workload capacity is not established.
- Local loopback exposure is the validated deployment scope; this is not a public or clinical production deployment.

## Documentation

| Guide | Topics |
| --- | --- |
| [Architecture](docs/architecture.md) | Data flow and trust boundaries |
| [Local setup and operations](docs/project_closure.md) | Provisioning, startup, shutdown and recovery |
| [Data engineering](docs/data_engineering.md) / [Airflow](docs/airflow.md) | Warehouse workflow and reconciliation |
| [Dashboard](docs/dashboard.md) | KPI definitions and suppression |
| [Model benchmark](docs/model_benchmark.md) | Evaluation and explainability |
| [LLM and RAG](docs/llm_rag.md) | Local AI contracts and evaluation |
| [API security](docs/api_security.md) / [Warehouse roles](docs/warehouse_roles.md) | Credentials, authorization and database permissions |
| [Data contract](docs/data_contract.md) / [Provenance](docs/dataset_provenance.md) | Source, labels and attribution |

## Dataset attribution

Clore, J., Cios, K., DeShazo, J., & Strack, B. (2014). *Diabetes 130-US Hospitals for Years 1999–2008* [Dataset]. UCI Machine Learning Repository. [DOI: 10.24432/C5230J](https://doi.org/10.24432/C5230J).

The dataset is distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The dataset license does not itself establish the licensing terms of other repository assets.
