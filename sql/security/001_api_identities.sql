-- Approved administrator only. No passwords are stored or changed here.
\set ON_ERROR_STOP on
BEGIN;
DO $roles$
DECLARE name text;
BEGIN
  IF current_database() <> 'healthcare' THEN RAISE EXCEPTION 'Wrong database'; END IF;
  FOREACH name IN ARRAY ARRAY['healthcare_api','healthcare_query'] LOOP
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname=name) THEN
      EXECUTE format('CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',name);
    END IF;
    IF EXISTS (SELECT FROM pg_roles WHERE rolname=name AND
      (NOT rolcanlogin OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls))
      OR EXISTS (SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member
        WHERE r.rolname=name AND NOT
          (name='healthcare_query' AND m.roleid='healthcare_nl2sql_reader'::regrole
           AND NOT m.admin_option AND NOT m.inherit_option AND m.set_option)) THEN
      RAISE EXCEPTION 'Unexpected attributes or memberships for %', name;
    END IF;
  END LOOP;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='healthcare_nl2sql_reader'
      AND NOT rolcanlogin AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolreplication AND NOT rolbypassrls)
     OR EXISTS (SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member
                WHERE r.rolname='healthcare_nl2sql_reader') THEN
    RAISE EXCEPTION 'Reader role requires review';
  END IF;
END
$roles$;
GRANT CONNECT ON DATABASE healthcare TO healthcare_api, healthcare_query;
GRANT USAGE ON SCHEMA public, analytics TO healthcare_api;
GRANT SELECT (username, password_hash, role, is_active) ON public.platform_users TO healthcare_api;
GRANT SELECT (chunk_id, source_name, chunk_index, content, embedding, search_vector)
  ON public.knowledge_chunks TO healthcare_api;
GRANT SELECT ON analytics.mart_readmission_kpis, analytics.mart_readmission_by_age,
  analytics.mart_readmission_by_gender, analytics.mart_readmission_by_race,
  analytics.mart_readmission_by_length_of_stay, analytics.mart_readmission_overall TO healthcare_api;
-- PostgreSQL 16 membership options. Query login has no inherited reader rights.
GRANT healthcare_nl2sql_reader TO healthcare_query WITH INHERIT FALSE, SET TRUE;
ALTER ROLE healthcare_query IN DATABASE healthcare SET default_transaction_read_only = on;
ALTER ROLE healthcare_query IN DATABASE healthcare SET statement_timeout = '5s';
-- Abort on unexpected PUBLIC, ownership or inherited access. Do not revoke
-- shared PUBLIC grants automatically: they may support other services.
DO $audit$
DECLARE obj record; role_name text; allowed boolean; col record;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['healthcare_api','healthcare_query','healthcare_nl2sql_reader'] LOOP
    IF has_database_privilege(role_name,current_database(),'CREATE') THEN
      RAISE EXCEPTION 'Unexpected database CREATE for %',role_name;
    END IF;
    IF EXISTS (
      SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
        AND p.prosecdef AND has_function_privilege(role_name,p.oid,'EXECUTE')
    ) THEN
      RAISE EXCEPTION 'Review executable security-definer functions for %',role_name;
    END IF;
    IF EXISTS (
      SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE c.relkind='S' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
        AND case when c.relkind='S' then has_sequence_privilege(role_name,c.oid,'USAGE,SELECT,UPDATE') else false end
    ) THEN
      RAISE EXCEPTION 'Unexpected sequence access for %',role_name;
    END IF;
    FOR obj IN SELECT n.oid AS ns, n.nspname, c.oid, c.relname
      FROM pg_namespace n LEFT JOIN pg_class c ON c.relnamespace=n.oid
        AND c.relkind IN ('r','p','v','m','f')
      WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
    LOOP
      IF has_schema_privilege(role_name,obj.ns,'CREATE') THEN
        RAISE EXCEPTION 'Unexpected schema CREATE for % on %',role_name,obj.nspname;
      END IF;
      IF obj.oid IS NULL THEN CONTINUE; END IF;
      allowed := (role_name='healthcare_api' AND
        ((obj.nspname='public' AND obj.relname IN ('platform_users','knowledge_chunks'))
         OR (obj.nspname='analytics' AND obj.relname IN
          ('mart_readmission_kpis','mart_readmission_by_age','mart_readmission_by_gender',
           'mart_readmission_by_race','mart_readmission_by_length_of_stay','mart_readmission_overall'))))
        OR (role_name='healthcare_nl2sql_reader' AND obj.nspname='analytics' AND obj.relname IN
          ('mart_readmission_kpis','mart_readmission_by_age','mart_readmission_by_gender',
           'mart_readmission_by_race','mart_readmission_by_length_of_stay'));
      IF has_table_privilege(role_name,obj.oid,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
        OR has_any_column_privilege(role_name,obj.oid,'INSERT,UPDATE,REFERENCES') THEN
        RAISE EXCEPTION 'Unexpected write access for % on %.%',role_name,obj.nspname,obj.relname;
      END IF;
      IF NOT allowed AND has_any_column_privilege(role_name,obj.oid,'SELECT') THEN
        RAISE EXCEPTION 'Unexpected read access for % on %.%',role_name,obj.nspname,obj.relname;
      END IF;
      IF role_name='healthcare_api' AND obj.nspname='public'
         AND obj.relname IN ('platform_users','knowledge_chunks') THEN
        FOR col IN SELECT attnum,attname FROM pg_attribute
          WHERE attrelid=obj.oid AND attnum>0 AND NOT attisdropped LOOP
          IF has_column_privilege(role_name,obj.oid,col.attnum,'SELECT') AND NOT
            ((obj.relname='platform_users' AND col.attname IN ('username','password_hash','role','is_active'))
             OR (obj.relname='knowledge_chunks' AND col.attname IN
                 ('chunk_id','source_name','chunk_index','content','embedding','search_vector'))) THEN
            RAISE EXCEPTION 'Unexpected column access on %.%.%',obj.nspname,obj.relname,col.attname;
          END IF;
        END LOOP;
      END IF;
    END LOOP;
  END LOOP;
END
$audit$;
COMMIT;
