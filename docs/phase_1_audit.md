# Phase 1 repository audit

## Existing assets to retain

- Original raw dataset at `data/raw/diabetes_130_raw.csv`.
- Exploratory notebook at `notebooks/01_eda.ipynb` as historical analysis.
- Power BI dashboard file and screenshot assets under `powerbi/`.
- Existing SQL and analysis script as legacy project material pending
  replacement by the PostgreSQL/dbt implementation in later phases.

## Issues identified for correction

1. Existing target preparation maps all non-`<30` values to zero, so unknown
   or missing labels can be silently treated as negative outcomes.
2. Existing notebook/script split encounters at row level rather than
   grouping by patient, allowing the same patient to leak across partitions.
3. Existing notebook forward-fills missing values, which can propagate
   unrelated row values.
4. Existing code does not consistently exclude both identifiers from model
   features.
5. Existing model evaluation reports limited metrics and the logged
   default-threshold recall is very low; the current model should not be
   described as clinically useful.
6. Existing `requirements.txt` is an environment freeze containing many
   unrelated Jupyter/transitive packages.
7. Existing `.gitignore` is too narrow. The repository also contains local
   environment and operating-system artifacts.

## Phase 1 implementation boundary

This phase adds a reusable data contract, validation utilities, grouped
splitting, preprocessing blueprint and unit tests. It does not yet implement
the PostgreSQL, Docker, dbt, Airflow, model benchmarking, API, or LLM layers.
Those belong to later approved phases.
