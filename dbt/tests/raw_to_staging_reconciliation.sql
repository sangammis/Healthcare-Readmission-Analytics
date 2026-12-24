-- Staging intentionally filters only missing encounter identifiers.
with source_counts as (
  select count(*) as total,
         count(*) filter (
           where nullif(nullif(trim(encounter_id), ''), '?') is null
         ) as excluded
  from {{ source('raw', 'raw_diabetes_encounters') }}
), staging_counts as (
  select count(*) as total from {{ ref('stg_diabetes_encounters') }}
)
select source_counts.total, source_counts.excluded, staging_counts.total
from source_counts cross join staging_counts
where source_counts.total <> source_counts.excluded + staging_counts.total
