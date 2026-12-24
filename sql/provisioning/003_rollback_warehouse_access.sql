-- Approved rollback only. Retains all data and schemas.
-- Assumes preflight recorded healthcare_app as owner of all six relations
-- and that the new roles had no pre-existing warehouse grants.
\set ON_ERROR_STOP on
BEGIN;
DO $rollback$
DECLARE item record; actual record;
BEGIN
  IF current_database() <> 'healthcare' THEN RAISE EXCEPTION 'Wrong database'; END IF;
  FOR item IN SELECT * FROM (VALUES
    ('analytics_staging','stg_diabetes_encounters','VIEW','v'),
    ('analytics','mart_readmission_kpis','TABLE','r'),
    ('analytics','mart_readmission_by_age','TABLE','r'),
    ('analytics','mart_readmission_by_gender','TABLE','r'),
    ('analytics','mart_readmission_by_race','TABLE','r'),
    ('analytics','mart_readmission_by_length_of_stay','TABLE','r')
  ) AS approved(s,t,kind,relkind) LOOP
    SELECT c.relkind::text AS kind, r.rolname AS owner INTO actual
    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      JOIN pg_roles r ON r.oid=c.relowner
    WHERE n.nspname=item.s AND c.relname=item.t;
    IF NOT FOUND OR actual.kind <> item.relkind
       OR actual.owner NOT IN ('healthcare_app','healthcare_dbt') THEN
      RAISE EXCEPTION 'Unexpected warehouse object %.%', item.s, item.t;
    END IF;
    EXECUTE format('ALTER %s %I.%I OWNER TO healthcare_app', item.kind, item.s, item.t);
  END LOOP;
END
$rollback$;
REVOKE USAGE, CREATE ON SCHEMA analytics, analytics_staging FROM healthcare_dbt;
REVOKE USAGE ON SCHEMA raw FROM healthcare_dbt;
REVOKE USAGE, CREATE ON SCHEMA raw FROM healthcare_loader;
ALTER DEFAULT PRIVILEGES FOR ROLE healthcare_loader IN SCHEMA raw
  REVOKE SELECT ON TABLES FROM healthcare_dbt;
DO $raw$
BEGIN
  IF to_regclass('raw.raw_diabetes_encounters') IS NOT NULL THEN
    REVOKE SELECT ON TABLE raw.raw_diabetes_encounters FROM healthcare_dbt;
  END IF;
END
$raw$;
-- Keep raw data, validation schemas, roles and reader grants for review.
COMMIT;
