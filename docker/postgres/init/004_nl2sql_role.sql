-- A dedicated role limits the NL-to-SQL agent to curated aggregate marts.
DO $$
BEGIN
    CREATE ROLE healthcare_nl2sql_reader NOLOGIN;
EXCEPTION
    WHEN duplicate_object THEN NULL;
END
$$;

CREATE SCHEMA IF NOT EXISTS analytics;
GRANT USAGE ON SCHEMA analytics TO healthcare_nl2sql_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO healthcare_nl2sql_reader;

DO $$
DECLARE
    runtime_role NAME := current_user;
BEGIN
    EXECUTE format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA analytics '
        'GRANT SELECT ON TABLES TO healthcare_nl2sql_reader',
        runtime_role
    );
    EXECUTE format(
        'GRANT healthcare_nl2sql_reader TO %I',
        runtime_role
    );
END
$$;
