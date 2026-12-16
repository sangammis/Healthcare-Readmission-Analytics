# PostgreSQL and dbt data engineering

## Local load

Start the local stack, then load the source CSV into a raw text table:

    docker compose up -d postgres
    docker compose exec api python scripts/load_raw_to_postgres.py

The loader preserves source values as text and uses PostgreSQL COPY. It does not
apply target mapping or silently impute missing values.

## dbt setup

Install the optional data-engineering dependencies in your local Python
environment:

    pip install -r requirements-data.txt

Copy dbt/profiles.yml.example to ~/.dbt/profiles.yml and set DBT_PASSWORD in
your shell environment. For a local Docker database use DBT_HOST=localhost,
DBT_PORT=5432, DBT_USER=healthcare_app, DBT_DBNAME=healthcare and
DBT_SCHEMA=analytics.

Run:

    dbt debug --project-dir dbt --profiles-dir ~/.dbt
    dbt run --project-dir dbt --profiles-dir ~/.dbt
    dbt test --project-dir dbt --profiles-dir ~/.dbt

The staging model casts numeric fields and preserves the dataset-defined
outcome mapping. The KPI mart aggregates by admission and discharge groups.
Identifiers are retained for traceability but must not be used as model
predictors. dbt tests enforce encounter uniqueness, patient presence and
accepted target values.

No encounter date exists in the source schema, so dbt does not claim a
temporal cohort or temporal validation. Feature availability at discharge
still requires field-level review before training or operational use.
