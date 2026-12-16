# PostgreSQL and dbt data engineering

## Local load

Start the local stack, then load the source CSV into a raw text table:

```bash
docker compose up --build -d postgres api
docker compose exec api python scripts/load_raw_to_postgres.py
```

The loader preserves source values as text and uses PostgreSQL COPY. It does not
apply target mapping or silently impute missing values. It refuses to truncate
a populated raw table unless `--replace` is explicitly supplied:

```bash
docker compose exec api python scripts/load_raw_to_postgres.py --replace
```

## dbt setup

Install the optional data-engineering dependencies in your local Python
environment:

```bash
pip install -r requirements-data.txt
```

Copy `dbt/profiles.yml.example` to `~/.dbt/profiles.yml` and set
`DBT_PASSWORD` in your shell environment. For a local Docker database use
`DBT_HOST=localhost`, `DBT_PORT=5432`, `DBT_USER=healthcare_app`,
`DBT_DBNAME=healthcare` and `DBT_SCHEMA=analytics`.

Run:

```bash
dbt debug --project-dir dbt --profiles-dir ~/.dbt
dbt run --project-dir dbt --profiles-dir ~/.dbt
dbt test --project-dir dbt --profiles-dir ~/.dbt
```

The staging model casts numeric fields and preserves the dataset-defined
outcome mapping. The KPI mart aggregates by admission and discharge groups.
Identifiers are retained for traceability but must not be used as model
predictors. dbt tests enforce encounter uniqueness, patient presence and
accepted target values.

dbt writes staging views to `analytics_staging` and curated aggregate marts
to `analytics`. The NL-to-SQL reader role is granted access only to the
curated `analytics` schema; it does not have access to patient-level staging
views. The custom schema macro intentionally keeps these two schemas separate.

No encounter date exists in the source schema, so dbt does not claim a
temporal cohort or temporal validation. Feature availability at discharge
still requires field-level review before training or operational use.
