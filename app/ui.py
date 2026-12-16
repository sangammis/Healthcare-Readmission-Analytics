"""Minimal Streamlit shell; domain workflows are added in subsequent slices."""
import requests
import streamlit as st
from app.config import get_settings
settings = get_settings()
st.set_page_config(page_title="Healthcare Readmission Intelligence", layout="wide")
st.title("Healthcare Readmission Intelligence Platform")
st.caption("Research and operational analytics prototype — not a clinical decision system.")
st.info("The original dataset analysis and Power BI dashboard remain part of this project.")
try:
    response = requests.get(f"{settings.api_base_url}/health/ready", timeout=4)
    if response.ok: st.success("API and database are ready")
    else: st.warning("API is running, but the database is not ready")
except requests.RequestException:
    st.warning("API is not reachable. Start Docker Compose and retry.")
st.subheader("Platform status")
st.write({"environment": settings.environment, "model_provider": settings.model_provider,
          "S3 configured": bool(settings.s3_bucket)})
st.markdown("API documentation is available at /docs.")
