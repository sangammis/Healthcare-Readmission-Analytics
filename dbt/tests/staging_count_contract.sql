select encounter_id
from {{ ref('stg_diabetes_encounters') }}
where length_of_stay_days < 0 or lab_procedure_count < 0
   or procedure_count < 0 or medication_count < 0
   or outpatient_visits < 0 or emergency_visits < 0
   or inpatient_visits < 0 or diagnosis_count < 0
