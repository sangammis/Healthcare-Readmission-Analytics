"""JWT authentication with server-side account and role checks."""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

import jwt
import psycopg
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings

bearer = HTTPBearer(auto_error=False)
ITERATIONS = 310_000
ROLES = {"admin", "analyst", "viewer"}
ISSUER = "healthcare-readmission"
AUDIENCE = "healthcare-api"


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters")
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return "$".join(("pbkdf2_sha256", str(ITERATIONS), salt.hex(), digest.hex()))


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = encoded.split("$", 3)
        rounds = int(iterations)
        salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
        if algorithm != "pbkdf2_sha256" or not 100_000 <= rounds <= 2_000_000:
            return False
        if len(salt) < 16 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, AttributeError):
        return False


# Equalize password work for unknown and disabled accounts.
_DUMMY_HASH = hash_password("not-a-real-account-password")


def create_access_token(username: str, role: str) -> str:
    settings = get_settings()
    if not username or role not in ROLES:
        raise ValueError("Invalid identity")
    now = datetime.now(timezone.utc)
    payload = {"sub": username, "role": role, "iat": now,
               "exp": now + timedelta(minutes=settings.auth_token_minutes),
               "iss": ISSUER, "aud": AUDIENCE}
    return jwt.encode(payload, settings.signing_key(), algorithm="HS256")


def authenticate_user(username: str, password: str) -> dict | None:
    settings = get_settings()
    with psycopg.connect(**settings.api_database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT username, password_hash, role, is_active FROM public.platform_users "
                "WHERE username = %s", (username,),
            )
            row = cursor.fetchone()
    valid = verify_password(password, row[1] if row and row[3] else _DUMMY_HASH)
    if not row or not row[3] or not valid or row[2] not in ROLES:
        return None
    return {"username": row[0], "role": row[2]}


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    settings = get_settings()
    try:
        key = settings.signing_key()
    except RuntimeError:
        raise HTTPException(status_code=503, detail="Authentication is not configured") from None
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        claims = jwt.decode(credentials.credentials, key, algorithms=["HS256"],
                            issuer=ISSUER, audience=AUDIENCE,
                            options={"require": ["sub", "role", "iat", "exp", "iss", "aud"]})
        if (not isinstance(claims["sub"], str) or not claims["sub"]
                or claims["role"] not in ROLES
                or claims["exp"] - claims["iat"] > settings.auth_token_minutes * 60):
            raise ValueError("Invalid claims")
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired token") from None
    with psycopg.connect(**settings.api_database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT role FROM public.platform_users WHERE username = %s AND is_active = TRUE",
                           (claims["sub"],))
            row = cursor.fetchone()
    if row is None or row[0] != claims["role"]:
        raise HTTPException(status_code=401, detail="Session expired or permissions changed")
    return {"username": claims["sub"], "role": row[0]}


def require_roles(*roles: str):
    def dependency(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail="Insufficient role")
        return user
    return dependency
