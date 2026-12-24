-- Read-only aggregate verification. Run only after approved publication.
\set ON_ERROR_STOP on
BEGIN READ ONLY;
SELECT 'raw' AS source, count(*) AS rows, count(DISTINCT encounter_id) AS distinct_ids
FROM raw.raw_diabetes_encounters
UNION ALL
SELECT 'public', count(*), count(DISTINCT encounter_id::text)
FROM public.raw_diabetes_encounters;
SELECT count(*) AS staging_rows,
       count(*) FILTER (WHERE target_early_readmission IS NULL) AS excluded_targets,
       count(*) FILTER (WHERE target_early_readmission = 1) AS positive_rows
FROM analytics_staging.stg_diabetes_encounters;
SELECT coalesce(sum(eligible_encounters),0) AS published_eligible,
       coalesce(sum(early_readmission_encounters),0) AS published_positive
FROM analytics.mart_readmission_kpis;
-- Authoritative totals; published subgroup sums above may be smaller.
SELECT total_encounters, eligible_encounters, early_readmission_encounters,
       early_readmission_rate, average_length_of_stay_days
FROM analytics.mart_readmission_overall;
SELECT has_table_privilege('healthcare_nl2sql_reader',
  'analytics.mart_readmission_overall', 'SELECT') AS nl2sql_can_read_overall;
ROLLBACK;
