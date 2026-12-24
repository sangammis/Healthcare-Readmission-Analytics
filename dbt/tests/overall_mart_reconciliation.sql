-- Independent source-label counts and staging stay average. No suppressed
-- subgroup sums are used. Missing encounter IDs are excluded from staging.
with raw_expected as (
    select count(*) as total,
           count(*) filter (
             where nullif(nullif(trim(encounter_id), ''), '?') is not null
               and trim(readmitted) in ('<30', '>30', 'NO')
           ) as eligible,
           count(*) filter (
             where nullif(nullif(trim(encounter_id), ''), '?') is not null
               and trim(readmitted) = '<30'
           ) as positive
    from {{ source('raw', 'raw_diabetes_encounters') }}
), stay_expected as (
    select avg(length_of_stay_days::numeric) as average_stay
    from {{ ref('stg_diabetes_encounters') }}
    where target_early_readmission is not null
), actual as (
    select * from {{ ref('mart_readmission_overall') }}
)
select actual.* from actual cross join raw_expected cross join stay_expected
where actual.total_encounters is distinct from raw_expected.total
   or actual.eligible_encounters is distinct from raw_expected.eligible
   or actual.early_readmission_encounters is distinct from raw_expected.positive
   or actual.average_length_of_stay_days is distinct from stay_expected.average_stay
