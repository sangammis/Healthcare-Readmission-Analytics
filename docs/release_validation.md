# Local release verification

The completed local release was validated with **257 automated tests passed, 0 failed, 0 skipped** (four existing dependency/convergence warnings). Offline dbt parsing and Git whitespace checks passed. Live verification included:

- Successful warehouse DAG execution and repeat-load idempotency, with source fingerprints and unchanged KPI results.
- Matching isolated and production marts, including the single-row overall mart.
- Verified database restore, restricted role access, JWT rejection, viewer denial, login throttling and request-size limits.
- Synthetic XGBoost batch scoring and TreeSHAP reconstruction; unchanged serving artifact and source CSV checksums.
- Cited RAG success, unsupported-question abstention and verified natural-language aggregate queries.
- Healthy API, Streamlit and Airflow endpoints.

For supported local development dependencies, install the relevant requirement files and run the suite from the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-ai.txt -r requirements-ml.txt \
  -r requirements-model-serving.txt -r requirements-dbt.txt
python -m pytest -q
```

Some tests require a locally available serving artifact to exercise fitted-model equivalence. The suite includes mocked integration tests; a fresh run is not a substitute for live database and runtime verification.

For repeatable runtime verification and release acceptance, see [setup and operations](setup.md). These are the recorded local release results, not a claim that a new installation has already passed the same checks.
