-- Missing targets may be excluded from marts. Unknown nonblank labels fail.
select encounter_id
from {{ source('raw', 'raw_diabetes_encounters') }}
where nullif(nullif(trim(encounter_id), ''), '?') is null
   or nullif(nullif(trim(patient_nbr), ''), '?') is null
   or trim(encounter_id) !~ '^[0-9]{1,19}$'
   or trim(patient_nbr) !~ '^[0-9]{1,19}$'
   or (nullif(nullif(trim(readmitted), ''), '?') is not null
       and trim(readmitted) not in ('<30', '>30', 'NO'))
