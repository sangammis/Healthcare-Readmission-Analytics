"""Defensive HTTP tests with synthetic keys and a mocked PostgreSQL boundary."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient

from app import auth, main
from app.config import Settings
from app.security import LoginLimiter


@pytest.fixture
def security(monkeypatch, tmp_path):
    key = tmp_path / "key"
    key.write_text("synthetic-test-signing-key-" * 3)
    password_file = tmp_path / "db"
    password_file.write_text("synthetic-db-password")
    settings = Settings(_env_file=None, db_host="test", jwt_secret_file=str(key),
                        api_db_password_file=str(password_file), prediction_enabled=False,
                        enable_nl2sql=False, enable_rag=False)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "settings", settings)
    monkeypatch.setattr(main, "login_limiter", LoginLimiter())
    monkeypatch.setattr(main, "dashboard_data", lambda: {"overall": {}})
    users = {"viewer": ["viewer", True], "analyst": ["analyst", True], "admin": ["admin", True]}
    encoded = auth.hash_password("synthetic-password-123")
    connection = MagicMock()
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    state = {}

    def execute(sql, params):
        state["sql"], state["username"] = sql, params[0]
    def fetchone():
        user = users.get(state["username"])
        if not user:
            return None
        if "password_hash" in state["sql"]:
            return (state["username"], encoded, user[0], user[1])
        return (user[0],) if user[1] else None
    cursor.execute.side_effect = execute
    cursor.fetchone.side_effect = fetchone
    monkeypatch.setattr(auth.psycopg, "connect", lambda **kwargs: connection)
    with TestClient(main.app) as client:
        yield SimpleNamespace(client=client, users=users, settings=settings, cursor=cursor)


def token(security, name="analyst"):
    response = security.client.post("/api/v1/auth/login", json={
        "username": name, "password": "synthetic-password-123"})
    assert response.status_code == 200
    return response.json()["access_token"]


def headers(value):
    return {"Authorization": f"Bearer {value}"}


def test_login_and_server_side_role_status(security):
    t = token(security)
    assert security.client.get("/api/v1/auth/me", headers=headers(t)).status_code == 200
    security.users["analyst"][0] = "viewer"
    assert security.client.get("/api/v1/auth/me", headers=headers(t)).status_code == 401
    security.users["analyst"][:] = ["analyst", False]
    assert security.client.get("/api/v1/auth/me", headers=headers(t)).status_code == 401
    assert security.client.post("/api/v1/auth/login", json={
        "username": "analyst", "password": "synthetic-password-123"}).status_code == 401


@pytest.mark.parametrize("role,status", [("viewer", 403), ("analyst", 503), ("admin", 503)])
def test_role_gates(security, role, status):
    h = headers(token(security, role))
    assert security.client.get("/api/v1/dashboard", headers=h).status_code == 200
    assert security.client.post("/api/v1/query", json={"question": "test"}, headers=h).status_code == status
    assert security.client.post("/api/v1/predict/batch", json={"records": [{}]}, headers=h).status_code == status
    assert security.client.post("/api/v1/knowledge/ask", json={"question": "test"}, headers=h).status_code == 503


def test_invalid_expired_tampered_and_missing_claims(security):
    now = datetime.now(timezone.utc)
    key = security.settings.signing_key()
    claims = {"sub": "analyst", "role": "analyst", "iat": now, "exp": now + timedelta(minutes=10),
              "iss": auth.ISSUER, "aud": auth.AUDIENCE}
    invalid = ["bad", jwt.encode(claims, "wrong-key-" * 5, algorithm="HS256"),
               jwt.encode({**claims, "exp": now - timedelta(seconds=1)}, key, algorithm="HS256"),
               jwt.encode({k: v for k, v in claims.items() if k != "exp"}, key, algorithm="HS256"),
               jwt.encode(claims, key, algorithm="HS384"),
               jwt.encode({**claims, "aud": "other"}, key, algorithm="HS256")]
    for value in invalid:
        response = security.client.get("/api/v1/auth/me", headers=headers(value))
        assert response.status_code == 401
        assert value not in response.text
    assert security.client.get("/api/v1/dashboard").status_code == 401


def test_bad_credentials_rate_limit_and_no_secret_echo(security):
    for _ in range(10):
        response = security.client.post("/api/v1/auth/login", json={
            "username": "missing", "password": "incorrect-secret"})
        assert response.status_code == 401 and "incorrect-secret" not in response.text
    response = security.client.post("/api/v1/auth/login", json={
        "username": "missing", "password": "incorrect-secret"})
    assert response.status_code == 429 and response.headers["retry-after"] == "60"


def test_body_limit_and_validation_redaction(security):
    response = security.client.post("/api/v1/auth/login", json={"password": "secret-marker"})
    assert response.status_code == 422 and "secret-marker" not in response.text
    response = security.client.post("/api/v1/auth/login", content=b"x" * (2 * 1024 * 1024 + 1))
    assert response.status_code == 413


def test_database_failure_is_sanitized(security, monkeypatch):
    def fail(**kwargs):
        raise psycopg.OperationalError("sensitive connection detail")
    monkeypatch.setattr(auth.psycopg, "connect", fail)
    response = security.client.post("/api/v1/auth/login", json={
        "username": "analyst", "password": "synthetic-password-123"})
    assert response.status_code == 503
    assert "sensitive" not in response.text


@pytest.mark.parametrize("error,status", [
    (psycopg.errors.QueryCanceled("private database detail"), 504),
    (psycopg.OperationalError("private database detail"), 503),
    (psycopg.errors.InsufficientPrivilege("private database detail"), 503),
])
def test_query_database_errors_are_sanitized(security, monkeypatch, error, status):
    security.settings.enable_nl2sql = True
    def fail(question):
        raise error
    monkeypatch.setattr(main, "run_nl2sql", fail)
    for role in ("analyst", "admin", "viewer"):
        response = security.client.post("/api/v1/query", json={"question": "test"},
                                        headers=headers(token(security, role)))
        assert response.status_code == (403 if role == "viewer" else status)
        assert "private database detail" not in response.text
