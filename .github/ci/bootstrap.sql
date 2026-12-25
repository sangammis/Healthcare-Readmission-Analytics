-- Isolated GitHub Actions PostgreSQL service only.
\set ON_ERROR_STOP on
\ir ../../docker/postgres/init/001_extensions.sql
\ir ../../docker/postgres/init/002_platform_auth.sql
\ir ../../docker/postgres/init/003_knowledge.sql
\ir ../../docker/postgres/init/004_nl2sql_role.sql
\ir ../../docker/postgres/init/005_raw_schema.sql
\ir ../../sql/provisioning/001_warehouse_roles.sql
\set raw_owner healthcare_raw_owner
\set loader_role healthcare_loader
\set dbt_role healthcare_dbt
\ir ../../sql/migrations/001_raw_schema.sql

-- The initial dbt build needs this identity before API grants are applied.
CREATE ROLE healthcare_api LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS;
\getenv loader_password CI_LOADER_PASSWORD
\getenv dbt_password CI_DBT_PASSWORD
SELECT format('ALTER ROLE healthcare_loader PASSWORD %L', :'loader_password') \gexec
SELECT format('ALTER ROLE healthcare_dbt PASSWORD %L', :'dbt_password') \gexec
