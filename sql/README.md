# PostgreSQL SQL assets

- platform/: ordered platform bootstrap migrations used by
  scripts/apply_migrations.py for operator-managed installations.
- migrations/: versioned raw-schema migration with explicit owner and service
  role prerequisites.
- provisioning/: warehouse identity, scoped access and rollback scripts.
- security/: API and query identity provisioning, permission preflight and
  scoped rollback.
- preflight/: read-only ownership, permission and warehouse verification.

Fresh PostgreSQL volumes also run the scripts in docker/postgres/init/.
Initialization does not rerun on existing volumes. Review the approval and
backup procedures in [warehouse roles](../docs/warehouse_roles.md) and
[API security](../docs/api_security.md) before running operator scripts.

Analytical transformations and reconciliation tests live in dbt/models/ and
dbt/tests/. The raw loader is scripts/load_raw_to_postgres.py. A dbt build can
commit individual models before a later failure; follow the recovery guide for
partial builds.
