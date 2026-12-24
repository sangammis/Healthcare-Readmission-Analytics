"""Aggregate dashboard contracts with a mocked PostgreSQL boundary."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import analytics
from app.dashboard_view import age_order, chart_frame, display_value, format_percent


def mock_marts(monkeypatch, rows):
    connection = MagicMock()
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchall.side_effect = rows
    monkeypatch.setattr(analytics.psycopg, "connect", lambda **kwargs: connection)
    monkeypatch.setattr(analytics, "get_settings", lambda: SimpleNamespace(
        api_database_connection_kwargs=lambda: {}))
    return cursor


def test_dashboard_formats_all_aggregate_rows(monkeypatch):
    cursor = mock_marts(monkeypatch, [
        [("[40-50)", 100, 10)], [("F", 120, 12)], [("Other", 40, 9)],
        [(3, 80, 12)], [("1", "2", 200, 30, Decimal("4.25"))],
        [(300, 250, 40, Decimal("0.16"), Decimal("4.2"))],
    ])
    result = analytics.dashboard_data()
    assert result["by_age"][0]["early_readmission_rate"] == 0.1
    assert result["by_gender"][0]["eligible_encounters"] == 120
    assert result["by_race"][0]["early_readmission_rate"] == 0.225
    assert result["by_length_of_stay"][0]["length_of_stay_days"] == 3
    assert result["published_kpis"][0]["average_length_of_stay_days"] == 4.25
    assert result["published_kpis"][0]["early_readmission_rate"] == 0.15
    assert result["overall"] == {"total_encounters": 300, "eligible_encounters": 250,
                                 "early_readmission_encounters": 40, "early_readmission_rate": 0.16,
                                 "average_length_of_stay_days": 4.2}
    queries = [call.args[0] for call in cursor.execute.call_args_list]
    assert len(queries) == 6
    assert all("FROM analytics.mart_readmission_" in query for query in queries)
    assert not any("stg_" in query or "raw." in query for query in queries)


def test_null_and_empty_aggregates_do_not_invent_values(monkeypatch):
    mock_marts(monkeypatch, [[(None, 0, 0)], [], [], [], [(None, None, None, None, None)],
                         [(0, 0, 0, None, None)]])
    result = analytics.dashboard_data()
    assert result["by_age"][0]["early_readmission_rate"] is None
    assert result["by_gender"] == []
    assert result["published_kpis"][0]["average_length_of_stay_days"] is None
    assert result["published_kpis"][0]["early_readmission_rate"] is None
    assert result["overall"]["early_readmission_rate"] is None
    assert result["overall"]["average_length_of_stay_days"] is None
    assert analytics.rate(1, 4) == 0.25
    assert analytics.rate(None, 4) is None


def test_percentage_and_ordering():
    assert format_percent(0.1234) == "12.3%"
    assert format_percent(None) == "Unavailable"
    assert display_value(0, "count") == "0"
    assert display_value(4.25, "days") == "4.2 days"
    assert sorted(["Unknown", "[90-100)", "[0-10)", "[10-20)"], key=age_order) == [
        "[0-10)", "[10-20)", "[90-100)", "Unknown"]
    frame = chart_frame([
        {"length_of_stay_days": 10, "eligible_encounters": 40,
         "early_readmission_encounters": 4, "early_readmission_rate": 0.1},
        {"length_of_stay_days": 2, "eligible_encounters": 50,
         "early_readmission_encounters": 10, "early_readmission_rate": 0.2},
    ], "length_of_stay_days")
    assert list(frame["length_of_stay_days"]) == [2, 10]
    assert list(frame["Readmission (%)"]) == [20, 10]
    assert chart_frame([], "race").empty


def test_dashboard_http_contract_and_auth(monkeypatch):
    from app import main
    mock_marts(monkeypatch, [[], [], [], [], [], [(0, 0, 0, None, None)]])
    main.app.dependency_overrides[main.current_user] = lambda: {"username": "test"}
    try:
        with TestClient(main.app) as client:
            response = client.get("/api/v1/dashboard")
        assert response.status_code == 200
        payload = response.json()
        assert payload["by_age"] == payload["by_gender"] == payload["by_race"] == []
        assert payload["by_length_of_stay"] == payload["published_kpis"] == []
        assert payload["overall"]["total_encounters"] == 0
    finally:
        main.app.dependency_overrides.pop(main.current_user, None)


def test_dashboard_unavailable_returns_503(monkeypatch):
    from app import main
    from fastapi import HTTPException

    def unavailable():
        raise psycopg.OperationalError("unavailable")

    monkeypatch.setattr(main, "dashboard_data", unavailable)
    with pytest.raises(HTTPException) as caught:
        main.aggregate_dashboard({"username": "test"})
    assert caught.value.status_code == 503


@pytest.mark.parametrize("rows", [[], [(1, 1, 0, 0, None), (2, 2, 0, 0, None)]])
def test_invalid_overall_mart_fails_closed(monkeypatch, rows):
    mock_marts(monkeypatch, [[], [], [], [], [], rows])
    with pytest.raises(RuntimeError, match="exactly one row"):
        analytics.dashboard_data()
