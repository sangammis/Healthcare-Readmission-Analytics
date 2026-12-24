-- Create the restricted reader only. Warehouse provisioning and dbt grant
-- SELECT on the five approved marts after those objects exist.
DO $role$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'healthcare_nl2sql_reader') THEN
        CREATE ROLE healthcare_nl2sql_reader NOLOGIN NOSUPERUSER NOCREATEDB
            NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
    IF NOT EXISTS (
        SELECT FROM pg_roles WHERE rolname = 'healthcare_nl2sql_reader'
          AND NOT rolcanlogin AND NOT rolsuper AND NOT rolcreatedb
          AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls
    ) OR EXISTS (
        SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
        WHERE r.rolname = 'healthcare_nl2sql_reader'
    ) THEN
        RAISE EXCEPTION 'NL2SQL reader requires independent review';
    END IF;
END
$role$;
CREATE SCHEMA IF NOT EXISTS analytics;
GRANT USAGE ON SCHEMA analytics TO healthcare_nl2sql_reader;
