# Healthcare Readmission Analytics

An end-to-end healthcare analytics and AI research platform built on 101,766 hospital encounters from the UCI Diabetes 130-US Hospitals dataset. It combines Airflow-orchestrated data ingestion, dbt data marts, interactive dashboards, explainable machine learning and a local AI knowledge assistant in Docker Compose.

**Local research prototype** · No paid LLM APIs · [Setup guide](docs/setup.md)

> Early readmission is defined by the source-dataset label, not independently verified 30-day readmission. This is not a clinical decision system. Do not upload real patient information.

## Dashboard preview

![Streamlit platform overview showing service status and five aggregate KPI cards](docs/images/streamlit-dashboard.webp)

*Streamlit dashboard running locally. The screenshot shows aggregate research data, not a publicly hosted application.*

[Original Power BI report and visual assets](powerbi/) · [Dashboard definitions](docs/dashboard.md)

The historical Power BI visual labels referring to patients represent encounters, not unique-patient counts.

## Key findings

| Metric | Dataset result |
| --- | ---: |
| Total encounters | 101,766 |
| Eligible encounters | 101,766 |
| Early readmission encounters | 11,357 |
| Early readmission rate | 11.16% |
| Average length of stay | 4.40 days |

- **Age:** The 20–29 age band ([20-30)) had the highest published age-specific rate: **14.24%** (236 / 1,657), compared with 11.16% overall.
- **Volume versus rate:** The 70–79 age band ([70-80)) accounted for **3,069** early readmission encounters (26,068 eligible), the largest count of any age band; its rate was 11.77%.
- **Length of stay:** Encounters lasting 10 days had a **14.35%** rate (336 / 2,342), compared with 8.18% for one-day stays (1,162 / 14,208). This is an observed association, not a causal effect.
- **Gender:** Published female and male rates were **11.25%** (6,152 / 54,708) and **11.06%** (5,205 / 47,055), respectively.

![Streamlit chart of early readmission rates by age band](docs/images/streamlit-age-band.webp)

*Age-band comparison from the running Streamlit dashboard (rates shown in percent).*

These are descriptive encounter-level results reproduced from the source CSV using the dbt target mapping and suppression rules (groups below 30 are not published). They are not individual risk predictions or evidence of clinical causality. See [data contract](docs/data_contract.md) and [KPI definitions](docs/dashboard.md).

## Model results

Eleven classifiers were compared on patient-grouped validation data using average precision (PR-AUC), with F1 as a tie-break. The selected XGBoost model was evaluated on the held-out partition of **20,153 encounters** (2,151 positives; 10.67% prevalence).

| Held-out metric | XGBoost | Constant-score, always-positive baseline |
| --- | ---: | ---: |
| PR-AUC (average precision) | 0.2062 | 0.1067 |
| Recall | 0.4077 | 1.0000 |
| Precision | 0.2002 | 0.1067 |
| F1 | 0.2685 | 0.1929 |

The baseline assigns the same score to every encounter and predicts positive for all; its average precision equals held-out prevalence. Baseline metrics are calculated directly from the reported test counts, while XGBoost metrics come from the original local benchmark report. No model was retrained for this comparison.

XGBoost achieved approximately 1.93× the baseline average precision, though its precision and recall remain modest. Its threshold (0.558) was selected using validation data only. Scores are uncalibrated and the results do not establish clinical validity. See [benchmark methodology and detailed results](docs/model_benchmark.md).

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

[Architecture and trust boundaries](docs/architecture.md)

## Features and technology stack

| Capability | Implementation |
| --- | --- |
| Warehouse | PostgreSQL raw schema, dbt staging and six aggregate marts; source validation and reconciliation |
| Orchestration | Manually triggered Airflow warehouse refresh; separate model-candidate workflow |
| Dashboards | Streamlit KPI cards and demographic, admission/discharge and length-of-stay analytics; historical Power BI report |
| Predictions | FastAPI batch scoring (up to 500 encounters), XGBoost and selected-row TreeSHAP |
| Knowledge assistant | Local embeddings, hybrid pgvector retrieval, cited RAG answers and insufficient-evidence abstention |
| Natural-language analytics | Local Qwen model, SQL validation and restricted read-only access to five allowlisted marts |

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

**Security:** JWT authentication and viewer/analyst/admin roles, scoped PostgreSQL identities, file-backed secrets, bounded requests and read-only SQL execution. [Security and permissions](docs/api_security.md) · [Warehouse identities](docs/warehouse_roles.md)

**Validation:** The completed local release passed 257 automated tests (0 failed, 0 skipped), offline dbt parsing, warehouse reconciliation, and live integration checks. [Release verification](docs/release_validation.md)

## Setup

Prerequisites: Git, Docker Desktop with Docker Compose, Python 3.11 for local development, and sufficient disk and memory resources.

```bash
git clone https://github.com/sangammis/Healthcare-Readmission-Analytics.git
cd Healthcare-Readmission-Analytics
```

**First installation:** Complete PostgreSQL, warehouse, credentials and account provisioning using the [setup guide](docs/setup.md). A fresh clone is not a provisioned installation.

Start an already provisioned installation:

```bash
docker compose up -d postgres api ui
docker compose ps
```

| Local service | Address |
| --- | --- |
| Streamlit UI | `http://127.0.0.1:8501` |
| API readiness | `http://127.0.0.1:8000/health/ready` |
| Airflow (orchestration profile) | `http://127.0.0.1:8080` |

Use [setup and operations](docs/setup.md) for profiles, feature configuration, recovery and runtime checks. The local URLs are available only on the machine running the stack.

## Limitations

- Retrospective 1999–2008 dataset; the source label is not a timestamp-verified 30-day outcome.
- Uncalibrated scores, modest predictive performance and no prospective clinical validation.
- Aggregate suppression is not a formal privacy guarantee.
- Generated SQL and RAG answers require human review despite guardrails.
- Validated on an 8 GB MacBook Air with CPU inference; concurrent workload capacity is not established.
- Local loopback deployment only, not a public or clinical production system.

## Further documentation

[Data engineering](docs/data_engineering.md) · [Airflow](docs/airflow.md) · [Data contract](docs/data_contract.md) · [RAG and NL-to-SQL](docs/llm_rag.md) · [Dataset provenance](docs/dataset_provenance.md)

## Dataset attribution

Clore, J., Cios, K., DeShazo, J., & Strack, B. (2014). *Diabetes 130-US Hospitals for Years 1999–2008* [Dataset]. UCI Machine Learning Repository. [DOI: 10.24432/C5230J](https://doi.org/10.24432/C5230J).

Dataset license: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This license does not establish the licensing terms of other repository assets.

## Licensing

Original project code is licensed under the [MIT License](LICENSE). The UCI dataset remains under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); see [dataset attribution](docs/dataset_provenance.md). Third-party materials retain their own licenses.
