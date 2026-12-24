-- Read-only catalog preflight. Supply raw_owner, loader_role, dbt_role.
\set ON_ERROR_STOP on
\if :{?reader_role}
\else
  \set reader_role healthcare_nl2sql_reader
\endif
BEGIN READ ONLY;
SELECT nspname AS schema_name, pg_get_userbyid(nspowner) AS owner
FROM pg_namespace WHERE nspname IN ('public','raw','analytics_staging','analytics')
ORDER BY nspname;
SELECT n.nspname AS schema_name, c.relname, c.relkind,
       pg_get_userbyid(c.relowner) AS owner
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE (n.nspname IN ('public','raw') AND c.relname IN
  ('raw_diabetes_encounters','raw_diabetes_encounters_backup_20261218'))
   OR n.nspname IN ('analytics_staging','analytics')
ORDER BY 1, 2;
SELECT member.rolname AS member, parent.rolname AS granted_role
FROM pg_auth_members m JOIN pg_roles member ON member.oid = m.member
JOIN pg_roles parent ON parent.oid = m.roleid
WHERE member.rolname IN (:'raw_owner', :'loader_role', :'dbt_role', :'reader_role')
   OR parent.rolname IN (:'raw_owner', :'loader_role', :'dbt_role', :'reader_role')
ORDER BY 1, 2;
SELECT rolname, rolsuper, rolcreaterole, rolcreatedb, rolcanlogin
FROM pg_roles WHERE rolname IN (:'raw_owner', :'loader_role', :'dbt_role', :'reader_role');
SELECT r.rolname, n.nspname, has_schema_privilege(r.oid, n.oid, 'USAGE') AS can_use,
       has_schema_privilege(r.oid, n.oid, 'CREATE') AS can_create
FROM pg_roles r CROSS JOIN pg_namespace n
WHERE r.rolname IN (:'raw_owner', :'loader_role', :'dbt_role', :'reader_role')
  AND n.nspname IN ('raw','analytics_staging','analytics')
ORDER BY 1, 2;
SELECT r.rolname, n.nspname, c.relname,
       has_table_privilege(r.oid,c.oid,'SELECT') AS can_select,
       has_table_privilege(r.oid,c.oid,'INSERT') AS can_insert,
       has_table_privilege(r.oid,c.oid,'TRUNCATE') AS can_truncate
FROM pg_roles r CROSS JOIN pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE r.rolname IN (:'raw_owner', :'loader_role', :'dbt_role', :'reader_role')
  AND c.relkind IN ('r','p','v','m')
  AND n.nspname IN ('raw','analytics_staging','analytics')
ORDER BY 1, 2, 3;
-- Direct view dependencies on the legacy and new raw tables.
SELECT DISTINCT sn.nspname AS source_schema, src.relname AS source_table,
       vn.nspname AS view_schema, v.relname AS view_name
FROM pg_depend d JOIN pg_rewrite rw ON rw.oid=d.objid
JOIN pg_class v ON v.oid=rw.ev_class JOIN pg_namespace vn ON vn.oid=v.relnamespace
JOIN pg_class src ON src.oid=d.refobjid JOIN pg_namespace sn ON sn.oid=src.relnamespace
WHERE d.classid='pg_rewrite'::regclass AND d.refclassid='pg_class'::regclass
  AND sn.nspname IN ('public','raw') AND src.relname='raw_diabetes_encounters'
  AND v.oid <> src.oid ORDER BY 1, 2, 3, 4;
ROLLBACK;
