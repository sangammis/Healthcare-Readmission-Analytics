"""Authenticated Streamlit workspace for analytics questions and knowledge retrieval."""
import hashlib
from io import BytesIO

import pandas as pd
import requests
import streamlit as st

from app.config import get_settings
from app.dashboard_view import chart_frame, display_value, format_percent

settings = get_settings()
st.set_page_config(
    page_title="Healthcare Readmission Intelligence",
    page_icon="🏥",
    layout="wide",
)
st.title("Healthcare Readmission Intelligence Platform")
st.caption(
    "Retrospective analytics research prototype — not a clinical decision "
    "or treatment recommendation system."
)

if "access_token" not in st.session_state:
    st.session_state.access_token = None


def api_request(method: str, path: str, **kwargs):
    headers = kwargs.pop("headers", {})
    if st.session_state.access_token:
        headers["Authorization"] = f"Bearer {st.session_state.access_token}"
    return requests.request(
        method,
        f"{settings.api_base_url.rstrip('/')}{path}",
        headers=headers,
        timeout=kwargs.pop("timeout", 120),
        **kwargs,
    )


if not st.session_state.access_token:
    st.subheader("Sign in")
    with st.form("login_form"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")
    if submitted:
        try:
            response = requests.post(
                f"{settings.api_base_url.rstrip('/')}/api/v1/auth/login",
                json={"username": username, "password": password},
                timeout=8,
            )
            if response.ok:
                st.session_state.access_token = response.json()["access_token"]
                st.rerun()
            st.error("Sign-in failed. Check your credentials or authentication configuration.")
        except requests.RequestException:
            st.error("The API is unavailable. Start the platform services and retry.")
    st.stop()

try:
    response = api_request("GET", "/api/v1/platform", timeout=8)
    if response.status_code == 401:
        st.session_state.access_token = None
        st.warning("Your session expired. Please sign in again.")
        st.rerun()
    response.raise_for_status()
    platform = response.json()
except requests.RequestException:
    st.error("The platform API is not reachable.")
    st.stop()

with st.sidebar:
    st.write(f"Signed in as **{platform['authenticated_user']}**")
    st.caption(f"Role: {platform['role']}")
    st.caption(f"Environment: {platform['environment']}")
    if st.button("Sign out"):
        st.session_state.access_token = None
        st.rerun()

overview, analytics, knowledge, predictions = st.tabs(
    ["Platform overview", "Ask analytics", "Knowledge assistant", "Batch predictions"]
)

with overview:
    st.subheader("Platform status")
    col1, col2, col3 = st.columns(3)
    col1.metric("Environment", platform["environment"])
    col2.metric("NL-to-SQL", "Enabled" if platform["nl2sql_enabled"] else "Disabled")
    col3.metric("RAG", "Enabled" if platform["rag_enabled"] else "Disabled")
    st.info(
        "The original exploratory analysis and Power BI assets are retained. "
        "The current outcome is dataset-defined early readmission, not an "
        "independently verified 30-day outcome."
    )
    st.markdown(
        "Use the analytics tab for approved aggregate KPI questions. "
        "Use the knowledge tab for answers grounded in approved documents."
    )
    if st.button("Refresh aggregate dashboard"):
        st.session_state.pop("aggregate_dashboard", None)
        try:
            response = api_request("GET", "/api/v1/dashboard")
            if response.ok:
                st.session_state.aggregate_dashboard = response.json()
            else:
                st.error(response.json().get("detail", "Dashboard unavailable."))
        except requests.RequestException:
            st.error("The dashboard API is unavailable.")
    dashboard = st.session_state.get("aggregate_dashboard")
    if dashboard is not None:
        overall = dashboard.get("overall") or {}
        cards = (
            ("Total encounters", "total_encounters", "count"),
            ("Eligible encounters", "eligible_encounters", "count"),
            ("Early readmissions", "early_readmission_encounters", "count"),
            ("Overall readmission rate", "early_readmission_rate", "rate"),
            ("Average length of stay", "average_length_of_stay_days", "days"),
        )
        for column, (label, key, kind) in zip(st.columns(5), cards):
            column.metric(label, display_value(overall.get(key), kind))
        if dashboard.get("overall_availability"):
            st.caption(dashboard["overall_availability"])
        for field, key, title in (
            ("by_age", "age_band", "Age band"),
            ("by_gender", "gender", "Gender"),
            ("by_race", "race", "Race"),
            ("by_length_of_stay", "length_of_stay_days", "Length of stay (days)"),
        ):
            st.subheader(f"Early readmission by {title.lower()}")
            frame = chart_frame(dashboard.get(field) or [], key)
            if frame.empty:
                st.info("No published groups are available.")
                continue
            chart = frame.dropna(subset=[key, "Readmission (%)"]).copy()
            if not chart.empty:
                chart[key] = chart[key].astype(str)
                st.bar_chart(chart.set_index(key)["Readmission (%)"])
            table = frame.drop(columns=["Readmission (%)"]).copy()
            table["early_readmission_rate"] = table["early_readmission_rate"].map(format_percent)
            st.dataframe(table, use_container_width=True)
        published = dashboard.get("published_kpis") or []
        if published:
            st.subheader("Published admission and discharge KPIs")
            kpis = pd.DataFrame(published)
            if "early_readmission_rate" in kpis:
                kpis["early_readmission_rate"] = kpis["early_readmission_rate"].map(format_percent)
            st.dataframe(kpis, use_container_width=True)
        st.caption(
            "Rates use the dataset-defined early-readmission label. Unknown targets "
            "are excluded and groups with fewer than 30 eligible encounters are suppressed. "
            "Published group totals can differ. For retrospective research use only."
        )

with analytics:
    st.subheader("Ask a question about approved analytics")
    st.caption(
        f"Approved schema: {platform['nl2sql_schema']} · "
        f"Tables: {', '.join(platform['nl2sql_allowed_tables'])}"
    )
    if platform["role"] not in {"admin", "analyst"}:
        st.warning("Your viewer role does not have permission to run analytics queries.")
    elif not platform["nl2sql_enabled"]:
        st.warning(
            "NL-to-SQL is disabled. Build the PostgreSQL/dbt analytics models, "
            "then set ENABLE_NL2SQL=true and restart the API."
        )
    else:
        with st.form("analytics_question_form"):
            question = st.text_area(
                "Analytics question",
                placeholder="Example: What is the early-readmission rate by admission type?",
                max_chars=1500,
            )
            ask_analytics = st.form_submit_button("Run analytics question")
        if ask_analytics:
            if not question.strip():
                st.warning("Enter a question first.")
            else:
                try:
                    result = api_request(
                        "POST", "/api/v1/query", json={"question": question},
                        timeout=(5, 700),
                    )
                    if result.ok:
                        payload = result.json()
                        st.markdown("**Generated SQL**")
                        st.code(payload.get("sql") or "-- no SQL returned", language="sql")
                        rows = payload.get("rows", [])
                        st.metric("Rows returned", len(rows))
                        if payload.get("llm_metrics"):
                            st.caption(f"Local model telemetry: {payload['llm_metrics']}")
                        if rows:
                            st.dataframe(pd.DataFrame(rows), use_container_width=True)
                        else:
                            st.info("The query completed without returning rows.")
                    else:
                        st.error(result.json().get("detail", "Analytics query failed."))
                except requests.RequestException:
                    st.error("The analytics service or local model is unavailable.")

with knowledge:
    st.subheader("Ask the approved knowledge base")
    if not platform["rag_enabled"]:
        st.warning(
            "RAG is disabled. Set INSTALL_AI=true and ENABLE_RAG=true, rebuild "
            "the API image, apply migrations, start Ollama and ingest approved documents."
        )
    else:
        with st.form("knowledge_question_form"):
            knowledge_question = st.text_area(
                "Knowledge question",
                placeholder="Ask about an approved policy or clinical guideline.",
                max_chars=1500,
            )
            ask_knowledge = st.form_submit_button("Ask knowledge assistant")
        if ask_knowledge:
            if not knowledge_question.strip():
                st.warning("Enter a question first.")
            else:
                try:
                    result = api_request(
                        "POST",
                        "/api/v1/knowledge/ask",
                        json={"question": knowledge_question},
                        timeout=(5, 350),
                    )
                    if result.ok:
                        payload = result.json()
                        st.markdown(payload.get("answer", "No answer returned."))
                        if payload.get("llm_metrics"):
                            st.caption(f"Local model telemetry: {payload['llm_metrics']}")
                        citations = payload.get("citations", [])
                        if citations:
                            st.markdown("**Retrieved sources**")
                            for citation in citations:
                                st.write(
                                    f"- {citation['source']} — chunk {citation['chunk']}"
                                )
                    else:
                        st.error(result.json().get("detail", "Knowledge query failed."))
                except requests.RequestException:
                    st.error("The knowledge service or local model is unavailable.")


with predictions:
    st.subheader("Batch readmission model scoring")
    st.caption(
        "Upload up to 500 encounter rows containing the selected model's input "
        "features. Identifier and outcome columns are removed before sending "
        "features to the API."
    )
    st.warning(
        "Research prototype only. Scores are not independently verified 30-day "
        "risks, clinical assessments or treatment recommendations. Do not upload "
        "real patient information or protected health information."
    )
    if platform["role"] not in {"admin", "analyst"}:
        st.warning("Your viewer role does not have permission to run predictions.")
    elif not platform["prediction_enabled"]:
        st.info(
            "Prediction serving is disabled. Train the benchmark model, enable "
            "INSTALL_MODEL_SERVING and PREDICTION_ENABLED, then rebuild the API."
        )
    else:
        prediction_file = st.file_uploader(
            "Encounter feature CSV",
            type=["csv"],
            help="Maximum 500 rows per request.",
        )
        if prediction_file is not None:
            try:
                upload_bytes = prediction_file.getvalue()
                input_frame = pd.read_csv(BytesIO(upload_bytes))
                if input_frame.empty:
                    st.error("The CSV must contain at least one encounter row.")
                    st.stop()
                upload_key = hashlib.sha256(upload_bytes).hexdigest()
                if st.session_state.get("prediction_upload_key") != upload_key:
                    st.session_state.pop("prediction_result", None)
                    st.session_state.pop("prediction_explanation", None)
                    st.session_state.prediction_upload_key = upload_key
                st.write(f"Loaded {len(input_frame):,} rows.")
                excluded = [
                    "encounter_id",
                    "patient_nbr",
                    "readmitted",
                    "target_early_readmission",
                ]
                model_features = input_frame.drop(columns=excluded, errors="ignore")
                model_features = model_features.astype(object).where(
                    pd.notna(model_features), None
                )
                if len(input_frame) > 500:
                    st.error("Please split the file into batches of 500 rows or fewer.")
                elif st.button("Generate predictions", type="primary"):
                    st.session_state.pop("prediction_result", None)
                    st.session_state.pop("prediction_explanation", None)
                    response = api_request(
                        "POST",
                        "/api/v1/predict/batch",
                        json={"records": model_features.to_dict(orient="records")},
                    )
                    if response.ok:
                        st.session_state.prediction_result = response.json()
                    else:
                        st.error(response.json().get("detail", "Prediction request failed."))
                payload = st.session_state.get("prediction_result")
                if payload and len(input_frame) <= 500:
                    prediction_frame = pd.DataFrame(payload["predictions"])
                    result_frame = pd.concat(
                        [
                            input_frame.reset_index(drop=True),
                            prediction_frame.drop(columns=["row_index"]),
                        ],
                        axis=1,
                    )
                    st.write(f"Model: **{payload['model_name']}**")
                    st.caption(
                        f"Threshold: {payload['threshold']:.5f} · "
                        f"Score type: {payload['score_type']}"
                    )
                    st.dataframe(result_frame, use_container_width=True)
                    st.download_button(
                        "Download prediction results",
                        result_frame.to_csv(index=False).encode("utf-8"),
                        file_name="readmission_predictions.csv",
                        mime="text/csv",
                    )
                    st.caption(payload["warning"])
                    capability = payload.get("explanation_capability", {})
                    if not capability.get("available", False):
                        st.info(capability.get("reason") or "Explanations are unavailable for this model.")
                        continue_explanation = False
                    else:
                        continue_explanation = True
                    row = None
                    if continue_explanation:
                        row = st.selectbox(
                            "Encounter row to explain",
                            range(len(input_frame)),
                            format_func=lambda i: f"Row {i + 1}",
                        )
                    if continue_explanation and st.button("Explain selected prediction"):
                        st.session_state.pop("prediction_explanation", None)
                        response = api_request(
                            "POST", "/api/v1/predict/batch",
                            json={
                                "records": [model_features.iloc[row].to_dict()],
                                "explain_row": 0,
                            },
                        )
                        if response.ok:
                            details = response.json()["explanation"]
                            if details.get("available", False):
                                st.session_state.prediction_explanation = (row, details)
                            else:
                                st.info(details.get("reason") or "Explanation unavailable.")
                        else:
                            st.error(response.json().get("detail", "Explanation failed."))
                    explanation = st.session_state.get("prediction_explanation")
                    if explanation and explanation[0] == row:
                        details = explanation[1]
                        st.caption(
                            "TreeSHAP contributions on the model's log odds scale. "
                            "These describe associations, not clinical causes."
                        )
                        st.bar_chart(
                            pd.DataFrame(details["contributions"]).set_index("feature")
                        )
                        st.caption(
                            f"Base value {details['base_value']:.3f} · "
                            f"Other contributions {details['other_contribution']:.3f} · "
                            f"Model output {details['model_output']:.3f}"
                        )
            except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError):
                st.error("The uploaded file could not be read as a valid CSV.")
            except requests.RequestException:
                st.error("The prediction API is unavailable.")
