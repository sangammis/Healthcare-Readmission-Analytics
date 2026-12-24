-- Compare each published group with staging. Groups below 30 are excluded
-- on both sides; unknown targets are excluded before grouping.
{% set marts = [
  ('mart_readmission_kpis', ['admission_type_id', 'discharge_disposition_id']),
  ('mart_readmission_by_age', ["coalesce(age_band, 'Unknown')"]),
  ('mart_readmission_by_gender', ["coalesce(gender, 'Unknown')"]),
  ('mart_readmission_by_race', ["coalesce(race, 'Unknown')"]),
  ('mart_readmission_by_length_of_stay', ['length_of_stay_days'])
] %}
{% set output_keys = [
  ['admission_type_id', 'discharge_disposition_id'], ['age_band'], ['gender'],
  ['race'], ['length_of_stay_days']
] %}
with expected as (
{% for model, keys in marts %}
  select '{{ model }}' as mart, jsonb_build_array({{ keys | join(', ') }}) as key,
         count(*) as eligible, sum(target_early_readmission)::bigint as positive
  from {{ ref('stg_diabetes_encounters') }}
  where target_early_readmission is not null
  group by {{ keys | join(', ') }}
  having count(*) >= 30
  {% if not loop.last %}union all{% endif %}
{% endfor %}
), actual as (
{% for model, keys in marts %}
  select '{{ model }}' as mart, jsonb_build_array({{ output_keys[loop.index0] | join(', ') }}) as key,
         eligible_encounters::bigint as eligible,
         early_readmission_encounters::bigint as positive
  from {{ ref(model) }}
  {% if not loop.last %}union all{% endif %}
{% endfor %}
), missing as (
  select * from expected except all select * from actual
), unexpected as (
  select * from actual except all select * from expected
)
select * from missing
union all
select * from unexpected
