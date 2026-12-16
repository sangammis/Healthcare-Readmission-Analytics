{{ config(materialized='view') }}

select
    nullif(nullif(trim(encounter_id), ''), '?')::bigint as encounter_id,
    nullif(nullif(trim(patient_nbr), ''), '?')::bigint as patient_nbr,
    nullif(nullif(trim(race), ''), '?') as race,
    nullif(nullif(trim(gender), ''), '?') as gender,
    nullif(nullif(trim(age), ''), '?') as age_band,
    nullif(nullif(trim(weight), ''), '?') as weight_band,
    nullif(nullif(trim(admission_type_id), ''), '?') as admission_type_id,
    nullif(nullif(trim(discharge_disposition_id), ''), '?') as discharge_disposition_id,
    nullif(nullif(trim(admission_source_id), ''), '?') as admission_source_id,
    nullif(nullif(trim(time_in_hospital), ''), '?')::integer as length_of_stay_days,
    nullif(nullif(trim(num_lab_procedures), ''), '?')::integer as lab_procedure_count,
    nullif(nullif(trim(num_procedures), ''), '?')::integer as procedure_count,
    nullif(nullif(trim(num_medications), ''), '?')::integer as medication_count,
    nullif(nullif(trim(number_outpatient), ''), '?')::integer as outpatient_visits,
    nullif(nullif(trim(number_emergency), ''), '?')::integer as emergency_visits,
    nullif(nullif(trim(number_inpatient), ''), '?')::integer as inpatient_visits,
    nullif(nullif(trim(number_diagnoses), ''), '?')::integer as diagnosis_count,
    case nullif(nullif(trim(readmitted), ''), '?')
        when '<30' then 1
        when '>30' then 0
        when 'NO' then 0
        else null
    end::smallint as target_early_readmission,
    nullif(nullif(trim(readmitted), ''), '?') as source_readmitted_label
from {{ source('raw', 'raw_diabetes_encounters') }}
where nullif(nullif(trim(encounter_id), ''), '?') is not null
