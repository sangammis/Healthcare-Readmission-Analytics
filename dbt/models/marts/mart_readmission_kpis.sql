{{ config(materialized='table', grants=mart_grants()) }}

select
    admission_type_id,
    discharge_disposition_id,
    count(*) as eligible_encounters,
    sum(target_early_readmission) as early_readmission_encounters,
    avg(target_early_readmission::numeric) as early_readmission_rate,
    avg(length_of_stay_days) as average_length_of_stay_days
from {{ ref('stg_diabetes_encounters') }}
where target_early_readmission is not null
group by admission_type_id, discharge_disposition_id
having count(*) >= 30
