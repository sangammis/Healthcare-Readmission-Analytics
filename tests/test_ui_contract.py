"""Exercise the Streamlit script with synthetic uploads and a stub HTTP API."""
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
import streamlit as st
from streamlit.testing.v1 import AppTest

import app.config


@pytest.fixture
def ui(monkeypatch):
    monkeypatch.setattr(app.config, "get_settings", lambda: SimpleNamespace(api_base_url="http://test"))
    state = {"upload": b"count,group\n1,A\n2,B\n", "available": True, "failure": False, "dashboard": None}
    monkeypatch.setattr(st, "file_uploader", lambda *a, **kw:
                        None if state["upload"] is None else BytesIO(state["upload"]))

    def request(method, url, **kwargs):
        if state["failure"] and url.endswith("/predict/batch"):
            raise requests.ConnectionError()
        if url.endswith("/platform"):
            payload = {"authenticated_user": "test", "role": "analyst", "environment": "test",
                       "nl2sql_enabled": False, "rag_enabled": False,
                       "prediction_enabled": True, "nl2sql_schema": "analytics",
                       "nl2sql_allowed_tables": []}
        elif url.endswith("/dashboard"):
            payload = state["dashboard"] or {
                "by_age": [{"age_band": "40", "eligible_encounters": 100,
                            "early_readmission_encounters": 10, "early_readmission_rate": 0.1}],
                "by_gender": [{"gender": "F", "eligible_encounters": 50,
                               "early_readmission_encounters": 10, "early_readmission_rate": 0.2}]}
        elif url.endswith("/predict/batch"):
            if "explain_row" in kwargs["json"]:
                payload = {"explanation": {"available": True, "base_value": 0.1,
                           "other_contribution": 0.0, "model_output": 0.3,
                           "contributions": [{"feature": "count", "contribution": 0.2}]}}
            else:
                payload = {"model_name": "test", "threshold": 0.5, "score_type": "probability",
                           "warning": "Research only",
                           "explanation_capability": {"available": state["available"],
                               "reason": "Unsupported estimator" if not state["available"] else None},
                           "predictions": [{"row_index": i, "model_score": 0.6}
                                           for i in range(len(kwargs["json"]["records"]))]}
        else:
            raise AssertionError(url)
        return SimpleNamespace(ok=True, status_code=200, json=lambda: payload,
                               raise_for_status=lambda: None)

    monkeypatch.setattr(requests, "request", request)
    test = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app/ui.py"))
    test.session_state["access_token"] = "test"
    test.run()
    assert not test.exception
    return test, state


def click(test, label):
    next(button for button in test.button if button.label == label).click().run()
    assert not test.exception


def test_upload_prediction_persistence_explanation_and_dashboard(ui):
    test, state = ui
    click(test, "Generate predictions")
    assert len(test.dataframe) >= 1
    assert "prediction_result" in test.session_state
    test.run()
    assert "prediction_result" in test.session_state
    click(test, "Explain selected prediction")
    assert "prediction_explanation" in test.session_state
    click(test, "Refresh aggregate dashboard")
    assert "aggregate_dashboard" in test.session_state
    state["upload"] = b"count,group\n3,C\n"
    test.run()
    assert "prediction_result" not in test.session_state


def test_unsupported_and_request_failure(ui):
    test, state = ui
    state["available"] = False
    click(test, "Generate predictions")
    assert any("Unsupported estimator" in item.value for item in test.info)
    assert not any(b.label == "Explain selected prediction" for b in test.button)
    state["failure"] = True
    click(test, "Generate predictions")
    assert any("API is unavailable" in item.value for item in test.error)


@pytest.mark.parametrize("upload", [b"", b'count,group\n"unterminated,A\n'])
def test_invalid_csv(ui, upload):
    test, state = ui
    state["upload"] = upload
    test.run()
    assert not test.exception
    assert any("valid CSV" in item.value for item in test.error)


def test_header_only_csv(ui):
    test, state = ui
    state["upload"] = b"count,group\n"
    test.run()
    assert not test.exception
    assert any("at least one" in item.value for item in test.error)


def test_dashboard_renders_cards_charts_and_qualifications(ui):
    test, state = ui
    def group(key, label):
        return {key: label, "eligible_encounters": 100, "early_readmission_encounters": 12,
                "early_readmission_rate": 0.12}
    state["dashboard"] = {
        "by_age": [group("age_band", "[40-50)")], "by_gender": [group("gender", "F")],
        "by_race": [group("race", "Other")],
        "by_length_of_stay": [group("length_of_stay_days", 3)],
        "published_kpis": [{"admission_type_id": "1", "discharge_disposition_id": "2",
                            "eligible_encounters": 100, "early_readmission_encounters": 12,
                            "early_readmission_rate": 0.12, "average_length_of_stay_days": 3.5}],
        "overall": {"total_encounters": None, "early_readmission_rate": None},
        "overall_availability": "Authoritative totals unavailable.",
    }
    click(test, "Refresh aggregate dashboard")
    assert any(m.label == "Total encounters" and m.value == "Unavailable" for m in test.metric)
    assert any(m.label == "Overall readmission rate" for m in test.metric)
    assert any("Published admission" in h.value for h in test.subheader)
    assert any("suppressed" in c.value for c in test.caption)
    assert any("12.0%" in str(table.value) for table in test.dataframe)


def test_empty_dashboard_renders_without_failure(ui):
    test, state = ui
    state["dashboard"] = {"by_age": [], "by_gender": [], "by_race": [],
                          "by_length_of_stay": [], "published_kpis": [], "overall": {}}
    click(test, "Refresh aggregate dashboard")
    assert sum("No published groups" in item.value for item in test.info) == 4


def test_authoritative_overall_cards_render(ui):
    test, state = ui
    state["dashboard"] = {
        "by_age": [], "by_gender": [], "by_race": [], "by_length_of_stay": [],
        "overall": {"total_encounters": 1000, "eligible_encounters": 800,
                    "early_readmission_encounters": 100, "early_readmission_rate": 0.125,
                    "average_length_of_stay_days": 4.5},
    }
    click(test, "Refresh aggregate dashboard")
    metrics = {metric.label: metric.value for metric in test.metric}
    assert metrics["Total encounters"] == "1,000"
    assert metrics["Eligible encounters"] == "800"
    assert metrics["Early readmissions"] == "100"
    assert metrics["Overall readmission rate"] == "12.5%"
    assert metrics["Average length of stay"] == "4.5 days"
