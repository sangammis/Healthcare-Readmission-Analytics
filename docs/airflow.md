# Optional Airflow orchestration

Airflow is an optional local orchestration profile. It is not started by the
default Docker Compose command and it does not provision cloud resources.

## What the DAG runs

The manually triggered `healthcare_readmission_refresh` DAG executes these
tasks in order:

1. Validate the full source CSV and stop if blocking data-contract checks fail.
2. Reload `raw_diabetes_encounters` in PostgreSQL.
3. Run dbt staging and KPI mart models.
4. Run dbt data tests.
5. Run the 11-candidate patient-grouped model benchmark and save the selected
   model artifact under `reports/`.

The raw loader is invoked with `--replace`, so the DAG deliberately replaces
the raw table with the repository CSV. The DAG has no schedule and runs only
when an authorized Airflow user manually triggers it.

## Start Airflow locally

Copy `.env.example` to `.env` if you have not already done so. Configure
unique values for `POSTGRES_PASSWORD`, `AIRFLOW_ADMIN_PASSWORD`,
`AIRFLOW_SECRET_KEY`, and `AIRFLOW_FERNET_KEY`.

Generate a Fernet key with Python in an environment that has the Airflow
cryptography dependency installed:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Generate a webserver secret with:

```bash
openssl rand -hex 32
```

Build and initialize the optional Airflow services:

```bash
docker compose --profile orchestration build airflow-init
docker compose --profile orchestration run --rm airflow-init
docker compose --profile orchestration up -d airflow-webserver airflow-scheduler
```

Open http://localhost:8080 and sign in with `AIRFLOW_ADMIN_USER` and
`AIRFLOW_ADMIN_PASSWORD`. Trigger `healthcare_readmission_refresh` manually.

Stop the optional services when orchestration is not needed:

```bash
docker compose stop airflow-webserver airflow-scheduler
```

## Resource and security notes

- Airflow uses LocalExecutor and shares the local PostgreSQL container/database
  with the application in this development profile. It uses the local database
  owner account for bootstrap convenience. Do not copy this database setup to
  production; use a separate metadata database and least-privilege credentials.
- The Airflow web UI is bound to loopback port 8080, not exposed to the LAN.
- The DAG is manual-only and allows one active run at a time.
- The ML benchmark can be CPU- and memory-intensive. On an 8 GB machine, avoid
  running Airflow, Ollama inference, model training and every application
  service simultaneously. Stop Ollama when it is not being used.
- Keep Airflow secrets in the untracked `.env` file. Do not commit them.
- This orchestration is for a retrospective research dataset, not clinical
  workflow automation.
