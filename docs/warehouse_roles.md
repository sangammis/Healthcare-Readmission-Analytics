# Warehouse identities and migration

All commands below require separate approval. They are preparation instructions
only. Do not print environment values, expanded Compose configuration, passwords
or database dumps. Use the existing audit worktree and a trusted local terminal.

## Design

`healthcare_raw_owner` owns the raw schema and cannot log in.
`healthcare_loader` owns the landing table and can create objects in raw.
`healthcare_dbt` reads raw and owns the six approved production relations.
It can create relations in the two production schemas and two reserved
validation schemas. It receives no database CREATE or elevated role membership.
The warehouse DAG uses the reserved `wh_approved` validation slot and permits
one active run. Do not run another dbt process against that slot concurrently.
The non-login `healthcare_nl2sql_reader` retains SELECT on the five marts only.
Audit inherited and PUBLIC privileges before claiming isolation.

The existing Airflow metadata and API still use healthcare_app. This is a
remaining security risk. The scheduler has access to both mounted secret files
and its metadata connection. The subprocess wrapper limits forwarded credentials
and redacts its child output. It does not isolate mutually untrusted DAG code.
Use only trusted DAGs and protect Airflow administrative access.

## Secure credentials

Choose a private directory outside the repository. Generate two unique strong
passwords in a password manager. Save each to its corresponding file without
printing it. This local helper prompts without echo and refuses to overwrite.

```bash
export WAREHOUSE_SECRETS_DIR="$HOME/.local/share/healthcare-warehouse-secrets"
install -d -m 700 "$WAREHOUSE_SECRETS_DIR"
python3 - "$WAREHOUSE_SECRETS_DIR" <<'PY'
import getpass, os, sys
from pathlib import Path
root = Path(sys.argv[1])
for role in ("healthcare_loader", "healthcare_dbt"):
    password = getpass.getpass(f"Password for {role}: ")
    if not password or "\n" in password or "\r" in password:
        raise SystemExit("Invalid password")
    path = root / (role + "_password")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        stream.write(password)
PY
```

After approved role creation, use an interactive administrator psql session and
run `\password healthcare_loader` and `\password healthcare_dbt`. Enter the
same respective passwords from the manager. These psql commands prompt and
avoid plaintext SQL and shell history. Do not use password arguments or echo
secrets. Retain a recovery copy in the password manager. Set
WAREHOUSE_SECRETS_DIR in the shell that launches Compose. On Docker Desktop,
verify the scheduler UID can read the mounted files without printing them.
If permissions fail, use the appropriate host UID for AIRFLOW_UID or arrange
a restricted readable group. Do not make secrets world-readable.

## Preflight and backup

The following commands are proposed, not executed. `healthcare_app` is the
confirmed local administrator. Confirm the target before proceeding.

```bash
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  -v raw_owner=healthcare_raw_owner -v loader_role=healthcare_loader \
  -v dbt_role=healthcare_dbt < sql/preflight/raw_warehouse.sql
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/preflight/verify_warehouse_roles.sql
```

Capture current ownership, ACLs, role memberships, active model and source
checksums, and deployed release/image identifiers. Backups contain patient
data and must be encrypted and access-controlled. Choose new paths outside
the repository, with sufficient space. A listing is not a restore test.
Restore into an approved isolated environment before cutover.

```bash
: "${BACKUP_FILE:?set a new protected database archive path}"
: "${GLOBALS_FILE:?set a new protected globals path}"
(umask 077; set -C
 docker compose exec -T postgres pg_dump -Fc -U healthcare_app -d healthcare > "$BACKUP_FILE"
 docker compose exec -T postgres pg_dumpall --globals-only --no-role-passwords -U healthcare_app > "$GLOBALS_FILE")
docker compose exec -T postgres pg_restore --list < "$BACKUP_FILE" > /dev/null
```

The globals dump omits passwords. Recover credentials from the password
manager. Verify backup success and stop on any error.

## Approved deployment order

1. Pause and drain warehouse tasks. Capture the previous release and image
   identifiers and verify backups. Approve ownership transfers of exactly the
   staging view and five marts, all currently owned by healthcare_app.
2. Provision roles, set passwords interactively, and run the raw migration
   and scoped ownership/access migration as administrator.

```bash
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/provisioning/001_warehouse_roles.sql
docker compose exec postgres psql -X -U healthcare_app -d healthcare
# In the interactive psql session run the two password commands above, then \q.
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  -v raw_owner=healthcare_raw_owner -v loader_role=healthcare_loader \
  -v dbt_role=healthcare_dbt < sql/migrations/001_raw_schema.sql
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/provisioning/002_warehouse_access.sql
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/preflight/verify_warehouse_roles.sql
```

The staging view initially still references the legacy public table. After
ownership transfer, the new owner may lack SELECT on that table until dbt
rebuilds the view against raw. Keep staging consumers in a maintenance window
through the successful rebuild. Do not grant broad public access to work around
this. Production marts remain separate tables until publication.

3. Check that neither service can create schemas or access legacy public
   patient tables. Check that the reader cannot write or read raw. Review
   PUBLIC grants and memberships. Stop on unexpected access. Confirm the
   original public tables and backups remain intact.
4. After separate runtime approval, build and recreate only Airflow services.
   Confirm the configured secret files are readable without displaying them.

```bash
docker compose --profile orchestration build airflow-scheduler airflow-webserver
docker compose --profile orchestration up -d --no-deps --force-recreate airflow-scheduler airflow-webserver
docker compose exec -T airflow-scheduler sh -c 'test -r /run/secrets/healthcare_loader_password && test -r /run/secrets/healthcare_dbt_password'
docker compose exec airflow-scheduler airflow dags list-import-errors
```

After setting passwords, verify actual password authentication over TCP.
These commands prompt without echo and execute read-only statements.

```bash
docker compose exec postgres psql -X -h 127.0.0.1 -U healthcare_loader -d healthcare -W \
  -c 'BEGIN READ ONLY; SELECT current_user, current_database(); ROLLBACK;'
docker compose exec postgres psql -X -h 127.0.0.1 -U healthcare_dbt -d healthcare -W \
  -c 'BEGIN READ ONLY; SELECT current_user, current_database(); ROLLBACK;'
```

5. Separately approve the warehouse run. Validate counts and KPIs and review
   the effective permissions again. Do not run candidate model training.

```bash
docker compose exec airflow-scheduler airflow dags trigger healthcare_readmission_refresh
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/preflight/verify_raw_warehouse.sql
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/preflight/verify_warehouse_roles.sql
```

These verification queries are read-only. Check DAG completion before them.
The reports volume is writable and separate from the read-only serving mount.
Each dbt model can commit independently. Keep consumers in the maintenance
window until all reconciliation tests pass.

## Rollback

Pause and drain the DAG. Preserve the failed build, raw table, validation
schemas and logs. If the ownership migration committed, verify the saved
preflight shows the six original owners were healthcare_app before running
the approved rollback as administrator.

```bash
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/provisioning/003_rollback_warehouse_access.sql
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/preflight/verify_warehouse_roles.sql
```

Restore the prior approved Airflow release and image from the retained
deployment snapshot, including its mounts. Do not reset the worktree. If the
production dbt build partially ran, rebuild the reviewed prior source in a
maintenance window or restore the verified backup into an isolated database
and plan a controlled recovery. The initial public raw tables were never
moved. Do not drop raw, roles or validation schemas as part of rollback.
Database CONNECT/TEMP grants and credentials remain pending separate review;
revoke only privileges shown to be newly introduced by the saved preflight.

## API identity

Stage 5 prepares a separately approved restricted API identity and dedicated
query connection. See [API security](api_security.md) for provisioning,
credential isolation and rollback. Airflow metadata remains a separate
privileged migration.
