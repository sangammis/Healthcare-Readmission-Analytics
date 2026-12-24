-- Read-only effective access audit. Run after approved provisioning.
\set ON_ERROR_STOP on
BEGIN READ ONLY;
SELECT current_database() AS database, pg_get_userbyid(datdba) AS owner
FROM pg_database WHERE datname=current_database();
SELECT rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls
FROM pg_roles WHERE rolname IN ('healthcare_raw_owner','healthcare_loader','healthcare_dbt',
                                'healthcare_nl2sql_reader','healthcare_app') ORDER BY 1;
SELECT member.rolname AS member, parent.rolname AS granted_role
FROM pg_auth_members m JOIN pg_roles member ON member.oid=m.member
JOIN pg_roles parent ON parent.oid=m.roleid
WHERE member.rolname IN ('healthcare_raw_owner','healthcare_loader','healthcare_dbt','healthcare_nl2sql_reader')
   OR parent.rolname IN ('healthcare_raw_owner','healthcare_loader','healthcare_dbt','healthcare_nl2sql_reader')
ORDER BY 1, 2;
SELECT r.rolname, has_database_privilege(r.oid, current_database(), 'CONNECT') AS can_connect,
  has_database_privilege(r.oid, current_database(), 'TEMP') AS can_temp,
  has_database_privilege(r.oid, current_database(), 'CREATE') AS can_create_schema
FROM pg_roles r WHERE r.rolname IN ('healthcare_raw_owner','healthcare_loader','healthcare_dbt','healthcare_nl2sql_reader');
SELECT r.rolname, n.nspname, pg_get_userbyid(n.nspowner) AS owner,
  has_schema_privilege(r.oid,n.oid,'USAGE') AS can_use,
  has_schema_privilege(r.oid,n.oid,'CREATE') AS can_create
FROM pg_roles r CROSS JOIN pg_namespace n
WHERE r.rolname IN ('healthcare_loader','healthcare_dbt','healthcare_nl2sql_reader')
  AND n.nspname IN ('public','raw','analytics','analytics_staging',
     'validation_wh_approved_analytics','validation_wh_approved_analytics_staging')
ORDER BY 1, 2;
SELECT r.rolname, n.nspname, c.relname, pg_get_userbyid(c.relowner) AS owner,
  has_table_privilege(r.oid,c.oid,'SELECT') AS can_select,
  has_table_privilege(r.oid,c.oid,'INSERT') AS can_insert,
  has_table_privilege(r.oid,c.oid,'UPDATE') AS can_update,
  has_table_privilege(r.oid,c.oid,'DELETE') AS can_delete,
  has_table_privilege(r.oid,c.oid,'TRUNCATE') AS can_truncate
FROM pg_roles r CROSS JOIN pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE r.rolname IN ('healthcare_loader','healthcare_dbt','healthcare_nl2sql_reader')
  AND c.relkind IN ('r','p','v','m')
  AND (n.nspname IN ('raw','analytics','analytics_staging',
      'validation_wh_approved_analytics','validation_wh_approved_analytics_staging')
    OR (n.nspname='public' AND c.relname IN ('platform_users','knowledge_chunks',
       'raw_diabetes_encounters','raw_diabetes_encounters_backup_20261218')))
ORDER BY 1, 2, 3;
ROLLBACK;
