# Healthcare Readmission Analytics

A retrospective healthcare analytics and machine-learning project using the
Diabetes 130-US Hospitals encounter dataset. The repository is being upgraded
incrementally while preserving the original exploratory analysis and Power BI
dashboard.

> **Research limitation:** the source label is dataset-defined. This project
> does not have exact subsequent readmission timestamps to independently
> establish a strict 30-day outcome. The current target is therefore described
> as the **dataset-defined early-readmission outcome**, not a verified
> 30-day prediction. This is a research and decision-support prototype, not a
> clinical decision system.

## Current scope

- Exploratory analysis retained from the original project.
- Data contract and dataset validation utilities.
- Patient-level grouped train/validation/test partitioning.
- Leakage-aware preprocessing blueprint.
- Existing Power BI dashboard assets retained.
- Future phases will add PostgreSQL, Docker Compose, dbt, orchestration,
  broader model benchmarking, MLflow, FastAPI and an AI-assisted interface.

## Target and prediction point

Prediction timing: **at discharge**.

| Source `readmitted` value | Binary target |
|---|---:|
| `<30` | 1 |
| `>30` | 0 |
| `NO` | 0 |
| Missing / unrecognized | Excluded and reported |

The target contract and feature-availability caveats are documented in
[`docs/data_contract.md`](docs/data_contract.md).

## Phase 1 — Data foundation

The reusable implementation is in `src/data_foundation.py`.

### Validate the raw CSV

From the repository root, install the dependencies and run:

```bash
python -m pip install -r requirements.txt
python scripts/validate_data.py
```

The default command reads `data/raw/diabetes_130_raw.csv` and writes
`reports/data_validation.json`. The report includes schema differences,
missing values, target-label counts, duplicate encounter identifiers and
missing patient identifiers.

You can override the paths:

```bash
python scripts/validate_data.py --input path/to/data.csv --output reports/my_report.json
```

### Run tests

```bash
python -m pytest -q
```

The tests use synthetic data to check target mapping, exclusion of unknown
labels, patient separation across partitions and identifier exclusion from
preprocessing feature selection.

## Existing Power BI dashboard

The original dashboard and screenshots remain under `powerbi/`. The dashboard
will be reviewed for alignment with the clarified target definition in a
later integration phase.

## Repository development workflow

Work is performed on feature branches. The default `main` branch is not
modified directly. Phase changes are reviewed before merging.

## Project documentation

- [Data contract](docs/data_contract.md)
- [Phase 1 audit](docs/phase_1_audit.md)
