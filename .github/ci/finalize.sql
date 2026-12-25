-- Run after all six production marts exist.
\set ON_ERROR_STOP on
\ir ../../sql/security/001_api_identities.sql
\getenv api_password CI_API_PASSWORD
\getenv query_password CI_QUERY_PASSWORD
SELECT format('ALTER ROLE healthcare_api PASSWORD %L', :'api_password') \gexec
SELECT format('ALTER ROLE healthcare_query PASSWORD %L', :'query_password') \gexec
