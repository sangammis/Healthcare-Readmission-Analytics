{% set marts = [
  ('mart_readmission_kpis', ['admission_type_id', 'discharge_disposition_id']),
  ('mart_readmission_by_age', ['age_band']),
  ('mart_readmission_by_gender', ['gender']),
  ('mart_readmission_by_race', ['race']),
  ('mart_readmission_by_length_of_stay', ['length_of_stay_days'])
] %}
with violations as (
{% for model, keys in marts %}
  select '{{ model }}' as mart, jsonb_build_array({{ keys | join(', ') }}) as key
  from {{ ref(model) }}
  group by {{ keys | join(', ') }}
  having count(*) > 1
  union all
  select '{{ model }}', jsonb_build_array({{ keys | join(', ') }})
  from {{ ref(model) }}
  where eligible_encounters < 30 or early_readmission_encounters < 0
     or early_readmission_encounters > eligible_encounters
     or early_readmission_rate < 0 or early_readmission_rate > 1
     or eligible_encounters is null or early_readmission_encounters is null
     or early_readmission_rate is null
     or abs(early_readmission_rate -
            early_readmission_encounters::numeric / nullif(eligible_encounters, 0)) > 0.0000000001
  {% if not loop.last %}union all{% endif %}
{% endfor %}
)
select * from violations
