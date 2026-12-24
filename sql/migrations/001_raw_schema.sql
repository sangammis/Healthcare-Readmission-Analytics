-- Operator-run psql migration. Requires existing, approved roles.
-- Supply raw_owner, loader_role and dbt_role with psql -v.
\set ON_ERROR_STOP on
\if :{?raw_owner}
\else
  \echo 'raw_owner is required'
  SELECT 1 / 0;
\endif
\if :{?loader_role}
\else
  \echo 'loader_role is required'
  SELECT 1 / 0;
\endif
\if :{?dbt_role}
\else
  \echo 'dbt_role is required'
  SELECT 1 / 0;
\endif
BEGIN;
SELECT count(*) = 3 AS roles_ok
FROM pg_roles WHERE rolname IN (:'raw_owner', :'loader_role', :'dbt_role') \gset
\if :roles_ok
\else
  \echo 'Three distinct existing roles are required'
  ROLLBACK;
  SELECT 1 / 0;
\endif
CREATE SCHEMA IF NOT EXISTS raw AUTHORIZATION :"raw_owner";
-- Fresh bootstrap may have created an empty raw schema as healthcare_app.
-- Transfer only that empty schema. Never transfer contained objects.
SELECT pg_get_userbyid(nspowner) = 'healthcare_app' AND NOT EXISTS (
  SELECT FROM pg_depend WHERE refclassid = 'pg_namespace'::regclass AND refobjid = n.oid
) AS bootstrap_transfer_ok
FROM pg_namespace n WHERE nspname = 'raw' \gset
\if :bootstrap_transfer_ok
  ALTER SCHEMA raw OWNER TO :"raw_owner";
\endif
SELECT pg_get_userbyid(nspowner) = :'raw_owner' AS owner_ok
FROM pg_namespace WHERE nspname = 'raw' \gset
\if :owner_ok
\else
  \echo 'Existing raw schema has a different owner; review manually'
  ROLLBACK;
  SELECT 1 / 0;
\endif
SELECT to_regclass('raw.raw_diabetes_encounters') IS NOT NULL AS table_exists \gset
\if :table_exists
  SELECT pg_get_userbyid(relowner) = :'loader_role' AND relkind = 'r' AS table_owner_ok
  FROM pg_class WHERE oid = 'raw.raw_diabetes_encounters'::regclass \gset
  \if :table_owner_ok
  \else
    \echo 'Existing raw table ownership or type requires review'
    ROLLBACK;
    SELECT 1 / 0;
  \endif
\endif
GRANT USAGE, CREATE ON SCHEMA raw TO :"loader_role";
GRANT USAGE ON SCHEMA raw TO :"dbt_role";
-- Applies only to future tables created by loader_role in raw.
ALTER DEFAULT PRIVILEGES FOR ROLE :"loader_role" IN SCHEMA raw
  GRANT SELECT ON TABLES TO :"dbt_role";
\if :table_exists
  GRANT SELECT ON TABLE raw.raw_diabetes_encounters TO :"dbt_role";
\endif
COMMIT;
