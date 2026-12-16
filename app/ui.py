"""Authenticated Streamlit shell for analyst users on a trusted local network."""
import requests
import streamlit as st
from app.config import get_settings
settings = get_settings()
st.set_page_config(page_title="Healthcare Readmission Intelligence", layout="wide")
st.title("Healthcare Readmission Intelligence Platform")
st.caption("Research and operational analytics prototype — not a clinical decision system.")

if "access_token" not in st.session_state:
    st.session_state.access_token = None

if not st.session_state.access_token:
    st.subheader("Sign in")
    with st.form("login_form"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")
    if submitted:
        try:
            response = requests.post(f"{settings.api_base_url}/api/v1/auth/login",
                                     json={"username": username, "password": password}, timeout=8)
            if response.ok:
                st.session_state.access_token = response.json()["access_token"]
                st.rerun()
            else:
                st.error("Sign-in failed. Check credentials or authentication configuration.")
        except requests.RequestException:
            st.error("The API is unavailable. Start the platform services and retry.")
    st.stop()

headers = {"Authorization": f"Bearer {st.session_state.access_token}"}
try:
    response = requests.get(f"{settings.api_base_url}/api/v1/platform", headers=headers, timeout=5)
    if response.status_code == 401:
        st.session_state.access_token = None
        st.warning("Your session expired. Please sign in again.")
        st.rerun()
    response.raise_for_status()
    platform = response.json()
except requests.RequestException:
    st.error("The platform API is not reachable.")
    st.stop()

st.sidebar.write(f"Signed in as **{platform['authenticated_user']}**")
st.sidebar.caption(f"Role: {platform['role']}")
if st.sidebar.button("Sign out"):
    st.session_state.access_token = None
    st.rerun()
st.info("The original dataset analysis and Power BI dashboard remain part of this project.")
st.subheader("Platform status")
st.write({"environment": platform["environment"], "model_provider": platform["model_provider"],
          "S3 configured": platform["cloud_storage_configured"]})
st.markdown("API documentation is available at /docs on the host running the API.")
