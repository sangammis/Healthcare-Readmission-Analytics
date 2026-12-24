-- Approved rollback only, after stopping API traffic and restoring prior dbt code.
-- Retains roles, passwords, accounts and all data.
\set ON_ERROR_STOP on
BEGIN;
DO $guard$
BEGIN
  IF current_database() <> 'healthcare' THEN RAISE EXCEPTION 'Wrong database'; END IF;
END
$guard$;
REVOKE SELECT ON analytics.mart_readmission_kpis, analytics.mart_readmission_by_age,
  analytics.mart_readmission_by_gender, analytics.mart_readmission_by_race,
  analytics.mart_readmission_by_length_of_stay, analytics.mart_readmission_overall FROM healthcare_api;
REVOKE SELECT (username, password_hash, role, is_active) ON public.platform_users FROM healthcare_api;
REVOKE SELECT (chunk_id, source_name, chunk_index, content, embedding, search_vector)
  ON public.knowledge_chunks FROM healthcare_api;
REVOKE USAGE ON SCHEMA public, analytics FROM healthcare_api;
REVOKE healthcare_nl2sql_reader FROM healthcare_query;
ALTER ROLE healthcare_query IN DATABASE healthcare RESET default_transaction_read_only;
ALTER ROLE healthcare_query IN DATABASE healthcare RESET statement_timeout;
REVOKE CONNECT ON DATABASE healthcare FROM healthcare_api, healthcare_query;
COMMIT;
