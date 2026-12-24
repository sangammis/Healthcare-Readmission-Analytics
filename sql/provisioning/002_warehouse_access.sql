-- Run after 001_warehouse_roles.sql and migrations/001_raw_schema.sql.
-- Transfers only the six explicitly approved production relations.
\set ON_ERROR_STOP on
BEGIN;
DO $access$
DECLARE item record; actual record; expected_owner text;
BEGIN
  IF current_database() <> 'healthcare' THEN RAISE EXCEPTION 'Wrong database'; END IF;
  IF NOT EXISTS (SELECT FROM pg_namespace n JOIN pg_roles r ON r.oid=n.nspowner
                 WHERE n.nspname='raw' AND r.rolname='healthcare_raw_owner') THEN
    RAISE EXCEPTION 'Run raw schema migration with healthcare_raw_owner first';
  END IF;
  IF (SELECT count(*) FROM pg_namespace n JOIN pg_roles r ON r.oid=n.nspowner
      WHERE n.nspname IN ('analytics','analytics_staging') AND r.rolname='healthcare_app') <> 2 THEN
    RAISE EXCEPTION 'Production schema ownership requires review';
  END IF;
  FOR item IN SELECT * FROM (VALUES
    ('analytics_staging','stg_diabetes_encounters','v'),
    ('analytics','mart_readmission_kpis','r'),
    ('analytics','mart_readmission_by_age','r'),
    ('analytics','mart_readmission_by_gender','r'),
    ('analytics','mart_readmission_by_race','r'),
    ('analytics','mart_readmission_by_length_of_stay','r')
  ) AS approved(s,t,k) LOOP
    SELECT c.relkind::text AS kind, r.rolname AS owner INTO actual
    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      JOIN pg_roles r ON r.oid=c.relowner
    WHERE n.nspname=item.s AND c.relname=item.t;
    IF NOT FOUND OR actual.kind <> item.k OR actual.owner NOT IN ('healthcare_app','healthcare_dbt') THEN
      RAISE EXCEPTION 'Unexpected or missing warehouse object %.%', item.s, item.t;
    END IF;
  END LOOP;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='healthcare_nl2sql_reader'
      AND NOT rolcanlogin AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolreplication AND NOT rolbypassrls) THEN
    RAISE EXCEPTION 'Unexpected reader attributes';
  END IF;
  FOR item IN SELECT * FROM (VALUES
    ('analytics_staging','stg_diabetes_encounters','VIEW'),
    ('analytics','mart_readmission_kpis','TABLE'),
    ('analytics','mart_readmission_by_age','TABLE'),
    ('analytics','mart_readmission_by_gender','TABLE'),
    ('analytics','mart_readmission_by_race','TABLE'),
    ('analytics','mart_readmission_by_length_of_stay','TABLE')
  ) AS approved(s,t,k) LOOP
    EXECUTE format('ALTER %s %I.%I OWNER TO healthcare_dbt', item.k, item.s, item.t);
  END LOOP;
END
$access$;
GRANT USAGE, CREATE ON SCHEMA analytics, analytics_staging TO healthcare_dbt;
GRANT USAGE ON SCHEMA analytics TO healthcare_nl2sql_reader;
GRANT SELECT ON TABLE analytics.mart_readmission_kpis, analytics.mart_readmission_by_age,
  analytics.mart_readmission_by_gender, analytics.mart_readmission_by_race,
  analytics.mart_readmission_by_length_of_stay TO healthcare_nl2sql_reader;
-- One reserved validation slot. The warehouse DAG permits one active run.
CREATE SCHEMA IF NOT EXISTS validation_wh_approved_analytics AUTHORIZATION healthcare_dbt;
CREATE SCHEMA IF NOT EXISTS validation_wh_approved_analytics_staging AUTHORIZATION healthcare_dbt;
DO $check$
BEGIN
  IF (SELECT count(*) FROM pg_namespace n JOIN pg_roles r ON r.oid=n.nspowner
      WHERE n.nspname IN ('validation_wh_approved_analytics','validation_wh_approved_analytics_staging')
        AND r.rolname='healthcare_dbt') <> 2 THEN
    RAISE EXCEPTION 'Validation schema owner mismatch';
  END IF;
END
$check$;
COMMIT;
