# Legacy MySQL prototype SQL

These files are preserved from the original project as historical reference.
They demonstrate the early six-column MySQL prototype, not the full
101,766-row, 50-column platform data model.

`02_data_loading.sql` uses MySQL `LOAD DATA INFILE` and is not PostgreSQL
compatible. The active project now uses `scripts/load_raw_to_postgres.py`,
PostgreSQL migrations under `sql/platform/`, and dbt models under
`dbt/models/`.

Do not use these legacy SQL files to produce current project metrics.
