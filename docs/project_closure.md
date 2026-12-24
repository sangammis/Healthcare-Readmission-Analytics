# Local setup and operations

## Scope and lineage

This is a local-first retrospective research platform, not a clinical decision
system. The dataset-defined early outcome is not a timestamp-verified 30-day
readmission. See [data contract](data_contract.md) and
[provenance](dataset_provenance.md).

The loader validates the source CSV and publishes to
`raw.raw_diabetes_encounters`. dbt builds a staging view in
`analytics_staging` and six aggregate marts in `analytics`. Airflow's manual
warehouse DAG validates an isolated namespace before production publication.
FastAPI serves aggregate dashboard data, authenticated batch predictions,
TreeSHAP explanations, optional cited RAG and guarded NL-to-SQL to Streamlit.
The selected XGBoost pipeline is served from a read-only artifact mount.
Candidate training is separate and does not promote models automatically.

## Access boundaries

The loader and dbt have distinct identities and scoped warehouse permissions.
`healthcare_api` reads approved dashboard aggregates, account fields and
knowledge chunks. Admins and analysts can submit predictions and queries;
viewers can access the dashboard and, when enabled, the knowledge assistant. NL-to-SQL is disabled by default. Its separate
`healthcare_query` login assumes `healthcare_nl2sql_reader` in a read-only
transaction with a five-second timeout. Only the five approved subgroup marts
are allowed. The overall mart is excluded. Airflow metadata still uses the
privileged application identity. Review effective privileges and PUBLIC grants
before deployment. See [API security](api_security.md) and
[warehouse roles](warehouse_roles.md).

## Provisioning and startup

These are operator instructions for use **after approval**. Run from the
project root. Preserve existing volumes and use the existing approved release
configuration. For a new installation, complete the role, raw schema, warehouse
and API provisioning procedures in [warehouse roles](warehouse_roles.md) and
[API security](api_security.md) before starting the application. For first-time setup, configure a unique PostgreSQL operator password in a
private local environment before starting the database alone with
`docker compose up -d postgres`. PostgreSQL initialization scripts run only on
an empty volume. Build and validate the
warehouse using the approved procedure in [data engineering](data_engineering.md).
Do not run migrations blindly against an existing installation.

Keep API, JWT, loader, dbt and optional query secrets in private files outside
the repository. The linked security guides describe non-echoing provisioning
and interactive PostgreSQL password setup. Set `PLATFORM_SECRETS_DIR` and
`WAREHOUSE_SECRETS_DIR` in the launch shell to those directories, and
`PLATFORM_SECRET_GID` and `AIRFLOW_UID` to the approved readable group and
scheduler UID. Configure required Compose database and Airflow settings through
the approved private environment mechanism. Never print expanded Compose
configuration, environment values or secret files. Do not use default passwords.
File ownership and container readability must be verified without printing
contents.

For an already provisioned installation, start the core services (do not recreate services with a different feature
configuration or Compose override than the installed release):

```bash
docker compose up -d postgres api ui
docker compose ps
curl --fail http://127.0.0.1:8000/health/ready
```

Open `http://127.0.0.1:8501` and sign in with an approved account. API
documentation routes are disabled. User creation is an operator action; see
[API security](api_security.md). The API readiness check requires the six
published marts and the restricted API identity.

For first-time Airflow setup, initialize metadata only with separate database
approval. On an existing installation, skip the init command and start the
existing scheduler and webserver:

```bash
docker compose --profile orchestration run --rm airflow-init
docker compose --profile orchestration up -d airflow-webserver airflow-scheduler
```

The init command migrates Airflow metadata. Do not trigger DAGs as a readiness
check. Airflow is at `http://127.0.0.1:8080`. Start the existing Docker Ollama
profile only when the model is already provisioned:

```bash
docker compose --profile llm up -d ollama
```

Enable RAG or prediction only with the corresponding API image dependencies,
cached embedding files and serving artifact. Build the API with
`INSTALL_AI=true` and/or `INSTALL_MODEL_SERVING=true` as required, then set
`ENABLE_RAG=true` and/or `PREDICTION_ENABLED=true` in the launch configuration.
See [RAG configuration](llm_rag.md) and [model serving](model_benchmark.md).
NL-to-SQL requires an independently provisioned query login, a private
`query_db_password` file and separate approval:

```bash
docker compose -f docker-compose.yml -f docker-compose.nl2sql.example.yml \
  --profile llm up -d api ollama
```

To stop services without deleting volumes:

```bash
docker compose --profile orchestration --profile llm stop
# If started with the query override, use the same files for subsequent commands.
docker compose -f docker-compose.yml -f docker-compose.nl2sql.example.yml \
  --profile orchestration --profile llm stop
```

Use the stop command matching the deployment. Never use volume removal as a
restart or migration procedure. Network bindings default to loopback. LAN
access requires separate TLS, firewall, authentication and proxy review.

## 8 GB operating profile

Keep PostgreSQL, API and UI available. Start Airflow only when needed for
manual warehouse work. Run dbt with one thread and avoid simultaneous
benchmark training and inference. Ollama limits parallel requests and loaded
models to one and has a 3 GiB container ceiling. The prior Qwen 2.5 3B cold load
caused severe Docker VM memory pressure. Keep the heavy workloads separate. A healthy model-presence check
does not prove inference capacity. Monitor host pressure, swap and
`docker stats --no-stream`; stop optional inference through the approved
operating procedure if pressure rises. Never assume all workloads fit together.

## Backup, recovery and rollback

Before an approved change, drain warehouse tasks and capture release/image
identifiers, ownership, ACLs, model and source checksums. Take a protected
PostgreSQL archive and globals backup without role passwords as described in
[warehouse roles](warehouse_roles.md). Store backups outside the repository
with restricted access and verify restoration in an isolated environment.
Retain the previous serving artifact and credentials in approved secure
storage. Never print backups or secrets.

A dbt build can partially publish across models. Keep consumers in a
maintenance window after failure, inspect the run and reconcile all marts
before reopening. Restore the reviewed prior release and verified database
backup in isolation first, or rerun the reviewed prior build with approval.
Use the scoped role rollback procedures in the linked guides only after
comparing saved ACLs. Preserve raw and legacy tables and volumes. If an API
release fails, restore the retained approved image and code and recreate only
the affected service after approval. Validate readiness and permissions again.

## Interpretation limits

Groups below 30 are suppressed in subgroup marts. Overall totals and
overlapping groups may reveal suppressed residuals; suppression is not a formal
privacy guarantee. Review audience and disclosure risk before sharing.
Model scores are uncalibrated and threshold-dependent, and retrospective
metrics do not establish clinical utility. TreeSHAP describes model
attributions, not causal effects. Generated SQL can be valid yet answer the
wrong question. Citation validation checks retrieved source membership,
not factual entailment. Review results against source evidence.

## Runtime verification

After explicit runtime approval, use the following read-only readiness checks
for the profiles actually deployed:

```bash
docker compose ps
curl --fail http://127.0.0.1:8000/health/live
curl --fail http://127.0.0.1:8000/health/ready
curl --fail --output /dev/null http://127.0.0.1:8501/_stcore/health
docker stats --no-stream
```

For the query override, use the same two `-f` options as at startup when
checking Compose status. Sign in through the UI with separate approved
analyst and viewer accounts. Verify dashboard totals, submit synthetic
prediction records as the analyst, and inspect a supported explanation.
Confirm viewer access to prediction and query is denied. If enabled, check
a supported RAG question and an unrelated question, then a permitted query
and a prohibited query. Do not record passwords, tokens or patient records.
Check existing Airflow run status in the UI without triggering a DAG.
Use the approved read-only verification scripts in the linked warehouse
and API security guides to recheck effective permissions and reconciliation.
Any live verification that accesses the database requires approval.

## Repeatable release acceptance checklist

The December 2026 local release completed the warehouse, security, dashboard,
prediction, TreeSHAP, RAG and permitted NL-to-SQL acceptance checks, with 257
automated tests passing. The following checklist is for subsequent releases or
new installations; it does not indicate outstanding implementation work.

- [ ] Confirm approved release, backups and effective database permissions.
- [ ] Check service health and authenticated login for each role.
- [ ] Compare dashboard aggregates and dbt reconciliation results.
- [ ] Verify synthetic batch predictions and per-record explanations.
- [ ] Verify a supported cited answer and an unsupported abstention if RAG is enabled.
- [ ] With separate approval, verify allowed and denied NL-to-SQL requests.
- [ ] Confirm warehouse DAG completion and unchanged serving artifact checksum.
- [ ] Review disclosure risk, tracked files and release documentation.

Runtime checks above require approval and do not establish clinical validity.
