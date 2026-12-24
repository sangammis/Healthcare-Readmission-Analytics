# PostgreSQL and dbt data engineering

The warehouse uses `raw.raw_diabetes_encounters`, a staging view in
`analytics_staging` and six aggregate tables in `analytics`. The source is
a static retrospective research CSV. Its checksum identifies a version; it
does not establish clinical or temporal freshness.

## Fresh installations

The PostgreSQL entrypoint runs `docker/postgres/init/` only for an empty
volume. `005_raw_schema.sql` creates the raw schema under the bootstrap
identity. It does not create service identities or grant access. Review
ownership and the provisioning migration below before using separate roles.
Never recreate a volume to apply a schema change.

## Existing installations

The legacy `public.raw_diabetes_encounters` and
`public.raw_diabetes_encounters_backup_20261218` must remain untouched.
The existing staging view may still depend on the public table. The new raw
schema is a separate location. No table is moved or renamed by the loader.

### Approval and preflight

These commands are **proposed operator actions**. Obtain explicit approval
for database access, backup, migration, publication and runtime changes.
Use approved existing role names and a protected backup path outside the
repository. The variables below contain role names and a file path only.
Authentication must be supplied through the operator's approved mechanism.

```bash
: "${MIGRATION_ROLE:?set approved migration role name}"
: "${BACKUP_ROLE:?set backup role name}"
: "${RAW_OWNER:?set existing raw schema owner role}"
: "${LOADER_ROLE:?set existing loader role}"
: "${DBT_ROLE:?set existing dbt role}"
: "${BACKUP_FILE:?set a new protected backup path}"

docker compose exec -T postgres psql -X -U "$MIGRATION_ROLE" -d healthcare \
  -v raw_owner="$RAW_OWNER" -v loader_role="$LOADER_ROLE" -v dbt_role="$DBT_ROLE" \
  < sql/preflight/raw_warehouse.sql
```

Review owners, effective privileges, role memberships, dependencies and the
existing backup's provenance. The three roles must already exist and be
distinct. The migration does not create roles. The loader needs TEMP on the
database, USAGE and CREATE on `raw`, and SELECT, INSERT and TRUNCATE on the
destination. The dbt role needs USAGE on `raw` and SELECT on the table.
A privileged migration operator must be able to assign the schema owner and
alter the loader's default privileges. The loader owns newly created tables.
If an existing raw schema or table has a different owner, the migration stops.
Review any broader inherited privileges separately.

### Backup and migration

Take a new protected backup and verify its archive listing. The listing is
not a restore test. Validate restoration in an approved isolated database
before relying on it. The backup contains sensitive data.

```bash
(
  umask 077
  set -C
  docker compose exec -T postgres pg_dump -Fc -U "$BACKUP_ROLE" -d healthcare > "$BACKUP_FILE"
)
docker compose exec -T postgres pg_restore --list < "$BACKUP_FILE" > /dev/null

docker compose exec -T postgres psql -X -U "$MIGRATION_ROLE" -d healthcare \
  -v ON_ERROR_STOP=1 -v raw_owner="$RAW_OWNER" \
  -v loader_role="$LOADER_ROLE" -v dbt_role="$DBT_ROLE" \
  < sql/migrations/001_raw_schema.sql
```

The migration is transactional and repeatable for the same approved owners.
It does not change the public tables or move the staging view. It grants
SELECT by default on future raw tables created by the loader. Review that
scope before approval. Existing raw table ownership must match the loader.
Provision the dedicated identities and file-backed secrets before deployment.
See [warehouse identities](warehouse_roles.md) for the ordered procedure.
Warehouse tasks fail closed if their credential file is missing.

### Load and validate

The warehouse DAG validates the source, records its checksum and row count,
and passes that report to the loader. The loader checks the original CSV
header, record count and checksum, takes a transaction-scoped advisory lock,
loads a temporary candidate, checks identifiers and publishes into the
existing table. Replacement requires `--replace`. It never renames or drops
the destination. Publication takes an exclusive lock and can briefly block
readers. Foreign-key dependencies can make TRUNCATE fail; do not add CASCADE.

A standalone approved load requires an existing successful validation report:

```bash
python scripts/validate_data.py --input "$SOURCE_CSV" --output "$VALIDATION_REPORT"
python scripts/load_raw_to_postgres.py --input "$SOURCE_CSV" \
  --validation-report "$VALIDATION_REPORT" --schema raw \
  --table raw_diabetes_encounters --replace
```

Run these only in an approved, configured environment. A COPY, validation or
publication error rolls back the database transaction. Receipts are written
after commit, so a receipt write failure requires checking the database
before retrying. Repeat loading with the same checksum and `--replace` gives
the same logical rows. A second simultaneous loader fails its lock check.

### Isolated dbt validation and production publication

The warehouse DAG uses the pre-provisioned `wh_approved` namespace and allows
one active run. The macro prefixes every output schema with
`validation_<namespace>_`. Explicit source schema and table variables are
required in validation mode. Other namespaces require separately approved
pre-provisioning or schema creation rights. Do not run concurrently against
the reserved slot. Validation schemas persist for
inspection and consume storage. Cleanup requires separate approval.

```bash
dbt build --project-dir dbt --profiles-dir "$DBT_PROFILES_DIR" \
  --vars '{"validation_namespace":"wh_approved","raw_source_schema":"raw","raw_source_table":"raw_diabetes_encounters"}'
```

Inspect candidate tests and compare counts and KPIs. Missing targets are
excluded from marts, and groups below 30 are suppressed. Reconciliation
compares eligible groups and positive counts against staging. The staging
view filters missing encounter IDs. Raw contract tests reject missing IDs and
unexpected nonblank labels.

Production publication is a separately approved operation. The production
schema names remain `analytics_staging` and `analytics`. The mart grant macro
requests SELECT for `healthcare_nl2sql_reader` and `healthcare_api` on the
five subgroup marts; the overall mart grants only the API identity. Provision
healthcare_api before production builds. Review the existing
grants and the dbt adapter's grant reconciliation before running it. Set
`mart_reader_role` only to the approved reader. Validation models receive no
production reader grant. The dbt role needs ownership or appropriate authority
over existing objects and CREATE on the output schemas. Validation namespaces
also require approved schema creation rights or pre-provisioning.

```bash
dbt run --project-dir dbt --profiles-dir "$DBT_PROFILES_DIR"
dbt test --project-dir dbt --profiles-dir "$DBT_PROFILES_DIR"
docker compose exec -T postgres psql -X -U "$MIGRATION_ROLE" -d healthcare \
  -v ON_ERROR_STOP=1 < sql/preflight/verify_raw_warehouse.sql
```

The reader also needs USAGE on the analytics schema; verify this separately.
The dbt table materialization may replace its managed relations and remove
its temporary backup relations. Review adapter behavior and take the approved
backup before authorizing publication.

A dbt run is **not atomic across models**. A failure can leave a mixture of
old and new marts. Keep consumers away from publication during an approved
maintenance window. Even a validated candidate does not guarantee production
publication succeeds. Check all tests and compare aggregates before reopening
access. Raw publication can also change an existing staging view immediately
if it already points at raw.

### Recovery

Before production publication, a failed isolated build leaves production
models unchanged. If raw publication has committed, it remains committed.
After a partial production build, keep the maintenance window open, inspect
the failed task and dbt artifacts, then either rerun the reviewed build or
restore the previous definitions and data from the approved backup in an
isolated recovery environment first. Do not blindly drop or rename tables.
For the initial cutover, the prior staging source can be selected with
`--vars '{"raw_source_schema":"public","raw_source_table":"raw_diabetes_encounters"}'`
and the reviewed production models rebuilt, subject to permissions and approval.
For subsequent releases, retain the previous raw data and warehouse snapshot
before publishing so rollback can restore that exact version. Preserve the
legacy public table and its backup. Recheck dependencies, grants, counts and
KPIs before reopening service.

No source event timestamp exists, so checksum and publication time in the
run receipt are operational provenance, not clinical freshness.

## Overall dashboard mart

The additive `mart_readmission_overall` counts raw rows and derives eligibility
and positive outcomes from staging. Its rate is positives divided by eligible
encounters. The stay average uses eligible records with known stay days.
See [dashboard](dashboard.md) for reconciliation, access, disclosure risks and
the isolated-then-production deployment sequence. The read-only
`sql/preflight/verify_raw_warehouse.sql` reports the new aggregate after
publication. Existing subgroup mart definitions remain unchanged.
