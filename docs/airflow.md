# Airflow orchestration

The optional `orchestration` Compose profile contains two manual DAGs.
No DAG is scheduled automatically.

## Warehouse refresh

`healthcare_readmission_refresh` runs source validation, raw publication,
an isolated dbt build, production dbt run and production dbt tests. It ends
after data quality validation. It never trains or promotes a model.

The DAG stores validation reports and load receipts in the `warehouse_reports`
volume under a numeric Airflow run ID. Validation uses the reserved
`validation_wh_approved_` schemas, with one active warehouse run. The source remains raw. A failed validation
leaves production dbt models untouched, although the raw publication has
already committed. Production dbt builds are not atomic across models.
See [data engineering](data_engineering.md) for approval gates, backup,
reconciliation and recovery.

## Candidate model training

`healthcare_readmission_model_candidates` trains only when manually triggered.
It writes a new directory per run and attempt in the `model_candidates`
volume. Each successful candidate includes a model, benchmark report and
SHA-256 manifest. Failed attempts remain isolated. The serving reports mount
is read-only in Airflow. No automatic promotion occurs.

For local candidate training after approval:

```bash
python scripts/run_model_candidate.py --input "$SOURCE_CSV" \
  --output-root "$CANDIDATE_ROOT" --run-id review_001
```

Review the patient-grouped validation and held-out test metrics, feature
contract, threshold, explanation support and artifact checksum independently.
Compare with the currently served model. Promotion requires separate approval,
a verified backup of the active artifact, and an explicit deployment procedure.
Do not copy a candidate over the live artifact while the API is serving.
Retain the previous version for rollback and validate the serving process after
an approved deployment. The candidate DAG never performs these steps.

## Proposed deployment

Do not deploy until database preflight, backup, role provisioning and raw
migration have been approved and completed. Provision the loader and dbt identities and file-backed credentials as described in
[warehouse identities](warehouse_roles.md). Set WAREHOUSE_SECRETS_DIR in the
Compose launch shell. Only the scheduler mounts these secrets. Keep the current Airflow
metadata configuration intact during this change. Drain any running DAG tasks
and pause the old refresh before replacing the Airflow code.

After separate runtime approval, rebuild and recreate only the Airflow
scheduler and webserver to apply the new image and mounts:

```bash
docker compose --profile orchestration build airflow-scheduler airflow-webserver
docker compose --profile orchestration up -d --no-deps --force-recreate airflow-scheduler airflow-webserver
docker compose exec airflow-scheduler airflow dags list
docker compose exec airflow-scheduler airflow dags list-import-errors
```

Check that the active serving artifact remains unchanged. Review the isolated
schema build and the production publication window before triggering:

```bash
docker compose exec airflow-scheduler airflow dags trigger healthcare_readmission_refresh
```

Trigger candidate training separately only when resources permit:

```bash
docker compose exec airflow-scheduler airflow dags trigger healthcare_readmission_model_candidates
```

These commands are examples for an approved deployment, not instructions to
run them during review. The Airflow UI is bound to loopback port 8080.
Do not print Compose's expanded configuration or environment values.

## Resource limits

On the 8 GB MacBook Air, run warehouse refresh and training separately.
Use one dbt thread in the profile when memory is tight. Avoid concurrent
Ollama inference and model benchmarking. Validation schemas and candidate
volumes consume disk space; review retention and obtain approval before cleanup.
Airflow metadata still uses the application identity. Warehouse subprocesses
use separate credentials. See the security limitations in [warehouse identities](warehouse_roles.md).
