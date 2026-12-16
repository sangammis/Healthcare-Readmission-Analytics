{{ config(materialized='view') }}

select
    cast(encounter_id as bigint) as encounter_id,
    cast(patient_nbr as bigint) as patient_nbr,
    nullif(trim(race), '?') as race,
    nullif(trim(gender), '?') as gender,
    nullif(trim(age), '?') as age_band,
    nullif(trim(weight), '?') as weight_band,
    nullif(trim(admission_type_id), '?') as admission_type_id,
    nullif(trim(discharge_disposition_id), '?') as discharge_disposition_id,
    nullif(trim(admission_source_id), '?') as admission_source_id,
    nullif(trim(time_in_hospital), '?')::integer as length_of_stay_days,
    nullif(trim(num_lab_procedures), '?')::integer as lab_procedure_count,
    nullif(trim(num_procedures), '?')::integer as procedure_count,
    nullif(trim(num_medications), '?')::integer as medication_count,
    nullif(trim(number_outpatient), '?')::integer as outpatient_visits,
    nullif(trim(number_emergency), '?')::integer as emergency_visits,
    nullif(trim(number_inpatient), '?')::integer as inpatient_visits,
    nullif(trim(number_diagnoses), '?')::integer as diagnosis_count,
    case trim(readmitted)
        when '<30' then 1
        when '>30' then 0
        when 'NO' then 0
        else null
    end::smallint as target_early_readmission,
    nullif(trim(readmitted), '?') as source_readmitted_label
from {{ source('raw', 'raw_diabetes_encounters') }}
where nullif(trim(encounter_id), '?') is not null
