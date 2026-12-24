-- Run as the approved cluster administrator. No passwords are stored here.
-- New login roles have no password until separately provisioned.
\set ON_ERROR_STOP on
BEGIN;
DO $roles$
DECLARE name text;
BEGIN
  IF current_database() <> 'healthcare' THEN
    RAISE EXCEPTION 'Expected healthcare database';
  END IF;
  FOREACH name IN ARRAY ARRAY['healthcare_raw_owner','healthcare_loader','healthcare_dbt'] LOOP
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = name) THEN
      EXECUTE format('CREATE ROLE %I %s NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',
        name, CASE WHEN name = 'healthcare_raw_owner' THEN 'NOLOGIN' ELSE 'LOGIN' END);
    END IF;
    IF EXISTS (
      SELECT FROM pg_roles WHERE rolname = name AND
        (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
         OR rolcanlogin <> (name <> 'healthcare_raw_owner'))
    ) OR EXISTS (
      SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member WHERE r.rolname=name
    ) THEN
      RAISE EXCEPTION 'Unexpected attributes or memberships for %', name;
    END IF;
  END LOOP;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='healthcare_nl2sql_reader'
      AND NOT rolcanlogin AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolreplication AND NOT rolbypassrls)
    OR EXISTS (SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member
               WHERE r.rolname='healthcare_nl2sql_reader') THEN
    RAISE EXCEPTION 'NL2SQL reader requires independent review';
  END IF;
END
$roles$;
GRANT CONNECT, TEMPORARY ON DATABASE healthcare TO healthcare_loader, healthcare_dbt;
COMMIT;
