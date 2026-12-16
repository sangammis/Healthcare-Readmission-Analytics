# SQL assets

- `platform/`: PostgreSQL platform migrations, applied in version order by
  `scripts/apply_migrations.py`.
- `legacy_mysql/`: preserved SQL from the original six-column MySQL prototype.
  These scripts are historical examples and are not part of the current
  PostgreSQL/dbt pipeline.

The active analytical transformations are in `dbt/models/`. The current
pipeline loads the complete raw CSV into PostgreSQL and builds staging views
and aggregate marts with dbt. Do not run the legacy MySQL scripts against the
new PostgreSQL schema.
