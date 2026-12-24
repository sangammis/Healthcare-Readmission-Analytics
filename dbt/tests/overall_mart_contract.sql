with overall as (
    select * from {{ ref('mart_readmission_overall') }}
)
select 'row_count' as issue from (select count(*) as row_count from overall) counts
where row_count <> 1
union all
select 'invalid_values' from overall
where total_encounters is null or eligible_encounters is null
   or early_readmission_encounters is null
   or total_encounters < 0 or eligible_encounters < 0 or early_readmission_encounters < 0
   or eligible_encounters > total_encounters
   or early_readmission_encounters > eligible_encounters
   or (eligible_encounters = 0 and early_readmission_rate is not null)
   or (eligible_encounters > 0 and (
       early_readmission_rate is null or early_readmission_rate < 0 or early_readmission_rate > 1
       or abs(early_readmission_rate -
              early_readmission_encounters::numeric / nullif(eligible_encounters, 0)) > 0.0000000001))
   or average_length_of_stay_days < 0
