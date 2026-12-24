-- Read-only audit; run before and after approved provisioning.
\set ON_ERROR_STOP on
BEGIN READ ONLY;
-- Do not select options, which may contain authentication secrets.
SELECT type, database, user_name, address, auth_method, error IS NOT NULL AS invalid_rule FROM pg_hba_file_rules;
SELECT rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls
FROM pg_roles WHERE rolname IN ('healthcare_api','healthcare_query','healthcare_nl2sql_reader');
SELECT member.rolname AS member, parent.rolname AS granted_role,
       m.admin_option, m.inherit_option, m.set_option
FROM pg_auth_members m JOIN pg_roles member ON member.oid=m.member
JOIN pg_roles parent ON parent.oid=m.roleid
WHERE member.rolname IN ('healthcare_api','healthcare_query','healthcare_nl2sql_reader')
ORDER BY 1,2;
SELECT r.rolname, d.datname, has_database_privilege(r.oid,d.oid,'CONNECT') AS can_connect,
       has_database_privilege(r.oid,d.oid,'CREATE') AS can_create
FROM pg_roles r CROSS JOIN pg_database d
WHERE r.rolname IN ('healthcare_api','healthcare_query','healthcare_nl2sql_reader')
  AND d.datallowconn ORDER BY 1,2;
SELECT r.rolname,n.nspname,pg_get_userbyid(n.nspowner) AS owner,
       has_schema_privilege(r.oid,n.oid,'USAGE') AS can_use,
       has_schema_privilege(r.oid,n.oid,'CREATE') AS can_create
FROM pg_roles r CROSS JOIN pg_namespace n
WHERE r.rolname IN ('healthcare_api','healthcare_query','healthcare_nl2sql_reader')
  AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' ORDER BY 1,2;
SELECT r.rolname,n.nspname,c.relname,pg_get_userbyid(c.relowner) AS owner,
       has_any_column_privilege(r.oid,c.oid,'SELECT') AS any_select,
       has_table_privilege(r.oid,c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
         OR has_any_column_privilege(r.oid,c.oid,'INSERT,UPDATE,REFERENCES') AS can_write
FROM pg_roles r CROSS JOIN pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE r.rolname IN ('healthcare_api','healthcare_query','healthcare_nl2sql_reader')
  AND c.relkind IN ('r','p','v','m','f')
  AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
ORDER BY 1,2,3;
SELECT r.rolname,c.relname,a.attname
FROM pg_roles r CROSS JOIN pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
WHERE r.rolname='healthcare_api' AND n.nspname='public'
  AND c.relname IN ('platform_users','knowledge_chunks')
  AND has_column_privilege(r.oid,c.oid,a.attnum,'SELECT') ORDER BY 2,3;
SELECT r.rolname,n.nspname,p.proname,pg_get_function_identity_arguments(p.oid) AS arguments
FROM pg_roles r CROSS JOIN pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
WHERE r.rolname IN ('healthcare_api','healthcare_query','healthcare_nl2sql_reader')
  AND p.prosecdef AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
  AND has_function_privilege(r.oid,p.oid,'EXECUTE') ORDER BY 1,2,3;
SELECT r.rolname,n.nspname,c.relname FROM pg_roles r CROSS JOIN pg_class c
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE r.rolname IN ('healthcare_api','healthcare_query','healthcare_nl2sql_reader')
  AND c.relkind='S' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
  AND case when c.relkind='S' then has_sequence_privilege(r.oid,c.oid,'USAGE,SELECT,UPDATE') else false end ORDER BY 1,2,3;
ROLLBACK;
