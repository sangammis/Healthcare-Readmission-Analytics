{{ config(materialized='table') }}

select
    length_of_stay_days,
    count(*) as eligible_encounters,
    sum(target_early_readmission) as early_readmission_encounters,
    avg(target_early_readmission::numeric) as early_readmission_rate,
    avg(num_lab_procedures) as average_lab_procedure_count
from {{ ref('stg_diabetes_encounters') }}
where target_early_readmission is not null
group by length_of_stay_days
