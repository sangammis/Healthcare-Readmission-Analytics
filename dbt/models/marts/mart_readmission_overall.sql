{{ config(materialized='table', grants=overall_mart_grants(),
          post_hook="{{ restrict_overall_mart() }}") }}

-- Total counts all raw source rows. Eligibility follows staging's nonmissing
-- encounter ID and recognized outcome. Average stay uses eligible rows with
-- a known stay; missing stays do not contribute to its denominator.
with raw_counts as (
    select count(*) as total_encounters
    from {{ source('raw', 'raw_diabetes_encounters') }}
), eligible as (
    select count(*) as eligible_encounters,
           count(*) filter (where target_early_readmission = 1) as early_readmission_encounters,
           avg(length_of_stay_days::numeric) as average_length_of_stay_days
    from {{ ref('stg_diabetes_encounters') }}
    where target_early_readmission is not null
)
select raw_counts.total_encounters, eligible.eligible_encounters,
       eligible.early_readmission_encounters,
       eligible.early_readmission_encounters::numeric / nullif(eligible.eligible_encounters, 0)
         as early_readmission_rate,
       eligible.average_length_of_stay_days
from raw_counts cross join eligible
