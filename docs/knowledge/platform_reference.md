# Healthcare Readmission Analytics — reference for review

Status: draft for knowledge-owner approval. This document has not been
ingested. It describes a retrospective research prototype.

## Dataset and outcome

The project uses the UCI Diabetes 130-US Hospitals dataset for 1999–2008
(DOI 10.24432/C5230J). The local source contains 101,766 encounter rows and
50 columns. The source is attributed to Clore, Cios, DeShazo and Strack.
The source label `readmitted` maps `<30` to positive and `>30` or `NO` to
negative. Missing or unrecognized labels are excluded from eligibility.
The source does not contain exact subsequent readmission timestamps, so
the outcome is dataset-defined early readmission, not an independently
verified strict 30-day outcome.

Dataset attribution — Clore, J., Cios, K., DeShazo, J., & Strack, B. (2014).
*Diabetes 130-US Hospitals for Years 1999-2008* [Dataset]. UCI Machine
Learning Repository. [Dataset page](https://archive.ics.uci.edu/dataset/296/diabetes+130-us+hospitals+for+years+1999-2008)
· [DOI](https://doi.org/10.24432/C5230J).
UCI lists the dataset under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
Retain attribution and the license notice when redistributing or adapting it.

## Warehouse and KPIs

Airflow orchestrates source validation, raw loading and dbt validation and
publication. PostgreSQL with pgvector stores the raw landing table, staging
view, aggregate marts and separate knowledge chunks. dbt publishes staging
in analytics_staging and marts in analytics. Model benchmarking is a
separate manually triggered workflow.

The overall mart counts all raw rows as total encounters. Eligible encounters
have a nonmissing staging encounter identifier and a recognized outcome.
Early readmissions count eligible records labeled `<30`. The overall rate is
early readmissions divided by eligible encounters, and is null when there
are no eligible encounters. Average stay uses known stay days among eligible
encounters. Subgroup marts cover age, gender, race, length of stay, and
admission/discharge combinations. They suppress groups below 30 eligible
encounters. Published subgroup counts can differ because of suppression.
Overall totals can reveal suppressed residuals when combined with groups.

## Machine learning and interpretation

The prediction point is discharge. Encounter and patient identifiers and the
outcome are excluded from predictors. Train, validation and test partitions
are grouped by patient. Preprocessing is fitted on training data. Candidates
are compared using validation average precision with F1 as a tie-break;
the threshold is selected on validation data. The selected candidate is
evaluated on the held-out test partition. Promotion is separate from training.

The deployed XGBoost model supports per-record TreeSHAP contributions on the
log-odds scale. Contributions describe associations in the fitted model,
not causal effects. Other estimators may not support explanations. Retrospective
evaluation does not establish prospective clinical performance, calibration
or suitability for treatment decisions.

## Platform capabilities and limits

FastAPI provides authenticated dashboard, batch prediction and knowledge
retrieval endpoints. Streamlit provides the interactive workspace. RAG
retrieves approved document chunks using vector and text search and returns
source citations when evidence supports an answer. Unsupported questions
should receive an insufficient-evidence response. NL-to-SQL is disabled by
default and is restricted to approved aggregate marts when separately enabled.

This is a research and portfolio platform. It must not be used for clinical
diagnosis or treatment recommendations. Do not ingest patient records or
unapproved documents. Human review is required for knowledge content and
answer quality.
