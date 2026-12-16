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
ALTER DEFAULT PRIVILEGES FOR ROLE healthcare_app IN SCHEMA analytics
    GRANT SELECT ON TABLES TO healthcare_nl2sql_reader;
GRANT healthcare_nl2sql_reader TO healthcare_app;
