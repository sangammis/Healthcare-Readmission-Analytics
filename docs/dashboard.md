# Aggregate dashboard

The authenticated `GET /api/v1/dashboard` endpoint reads only the six
published `analytics` marts, including the overall mart. It retains `by_age` and `by_gender` and adds
`by_race`, `by_length_of_stay` and `published_kpis`. The last contains
admission-type/discharge-disposition groups and their published average stay.
Counts and rates refer to eligible encounters with known dataset labels.
Group rates are positive counts divided by eligible counts.

## Published columns and qualifications

- Age, gender and race marts contain the group, eligible count, positive count,
  rate and average length of stay.
- The length-of-stay mart contains days, counts, rate and average lab procedures.
- The admission/discharge KPI mart contains both identifiers, counts, rate and
  average length of stay.

All five models filter unknown targets and apply `HAVING count(*) >= 30`.
Age and gender both group missing values into `Unknown`. A read-only inspection of the deployed marts found 101,766 published age
encounters across ten groups and 101,763 published gender encounters across
two groups (Female and Male). Given the same staging snapshot, their
pre-suppression eligible totals must agree. The difference of three in
published counts therefore represents a net difference in suppressed groups,
assuming the builds reconcile. The published marts do not
identify the suppressed groups or their counts. The exact group attribution
cannot be verified from these aggregates alone. Do not infer or expose small
group counts. A separately approved restricted reconciliation would be needed
to establish attribution.

## Authoritative overall aggregate

`mart_readmission_overall` publishes exactly one row, including for empty
input. Total encounters counts raw rows, including rows with missing encounter
IDs. Eligibility follows staging, requiring a nonmissing encounter ID and a
recognized outcome (`<30`, `>30`, or `NO`). Positive encounters have
`<30`. Rate is positives divided by eligible encounters, and is null when
the denominator is zero. Average stay is the mean of known stay days among
eligible encounters and is null when none have a known stay. These values
come directly from raw and staging, without summing suppressed groups.

## Disclosure and access

Small-group suppression is not a formal privacy guarantee. Overall totals
combined with published groups can reveal suppressed residual counts, and
overlapping group breakdowns can enable further inference. Review audience,
minimum group sizes and disclosure risk before publication. The current
endpoint exposes overall values to every authenticated user, including viewers.
Database role restrictions alone do not change this application audience. Restrict overall
access to approved dashboard identities. Do not expose the overall mart through
NL-to-SQL. If disclosure risk is unacceptable, withhold overall access or
design a reviewed suppression policy before deployment.

The dbt model revokes PUBLIC and NL-to-SQL reader access. Production dbt
reapplies SELECT to healthcare_api after each rebuild. Validation builds do
not grant API access. Provision the API identity before running production
dbt, and verify grants after publication. See [API security](api_security.md).
The current NL-to-SQL implementation uses SET LOCAL ROLE on its dedicated
query connection.
The overall mart remains outside the NL-to-SQL allowlist.

## Deployment and verification

After explicit approval, pause and drain warehouse tasks, record the current
release and image identifiers, and verify a protected database backup. The
reserved validation slot must not be used concurrently. Deploy the reviewed
code to the Airflow bind mounts using the approved release process. With the
existing scheduler credential wrapper, run the following commands from the
project root. They require separate approval and a maintenance window.

```bash
docker compose exec -T airflow-scheduler \
  /opt/airflow/venvs/pipeline/bin/python /opt/airflow/project/scripts/run_warehouse_task.py dbt \
  --log-path /tmp/overall-validation-logs build \
  --project-dir /opt/airflow/project/dbt \
  --profiles-dir /opt/airflow/project/airflow/dbt_profiles \
  --target-path /tmp/overall-validation-target --indirect-selection cautious \
  --select +mart_readmission_overall overall_mart_reconciliation overall_mart_contract \
  --vars '{"validation_namespace":"wh_approved","raw_source_schema":"raw","raw_source_table":"raw_diabetes_encounters"}'

docker compose exec -T airflow-scheduler \
  /opt/airflow/venvs/pipeline/bin/python /opt/airflow/project/scripts/run_warehouse_task.py dbt \
  --log-path /tmp/overall-production-logs build \
  --project-dir /opt/airflow/project/dbt \
  --profiles-dir /opt/airflow/project/airflow/dbt_profiles \
  --target-path /tmp/overall-production-target --indirect-selection cautious \
  --select mart_readmission_overall overall_mart_reconciliation overall_mart_contract
```

The first command builds only the isolated staging and overall model. The
second creates the production mart using the existing staging view. Check
all tests and effective grants before deploying API and UI images. Run the
read-only warehouse verification as an approved operator.

```bash
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/preflight/verify_raw_warehouse.sql
docker compose build api ui
docker compose up -d --no-deps --force-recreate api ui
```

Validate the authenticated dashboard and existing workflows. If publication
fails, keep the maintenance window open and inspect the failed model and
tests. If API deployment fails, restore the previous approved API/UI images
and code release. The additive mart may remain in place pending review;
avoid dropping it or modifying the five existing marts during rollback.
Resume warehouse tasks only after verification. A dbt build is not atomic
across models.

The label is dataset-defined early readmission. This retrospective research
prototype is unsuitable for clinical decision making.
