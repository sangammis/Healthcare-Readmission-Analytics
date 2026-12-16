"""Minimal JWT authentication and role claims for the LAN prototype."""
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

def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters")
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return "$".join(("pbkdf2_sha256", str(ITERATIONS), salt.hex(), digest.hex()))

def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(actual.hex(), digest_hex)
    except (ValueError, TypeError):
        return False

def create_access_token(username: str, role: str) -> str:
    settings = get_settings()
    if not settings.jwt_secret:
        raise RuntimeError("JWT_SECRET must be configured before authentication can be used")
    now = datetime.now(timezone.utc)
    payload = {"sub": username, "role": role, "iat": now,
               "exp": now + timedelta(minutes=settings.auth_token_minutes)}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")

def authenticate_user(username: str, password: str) -> dict | None:
    settings = get_settings()
    with psycopg.connect(**settings.database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT username, password_hash, role, is_active FROM platform_users WHERE username = %s",
                (username,),
            )
            row = cursor.fetchone()
    if not row or not row[3] or not verify_password(password, row[1]):
        return None
    return {"username": row[0], "role": row[2]}

def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    settings = get_settings()
    if not settings.jwt_secret:
        raise HTTPException(status_code=503, detail="Authentication is not configured")
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    try:
        claims = jwt.decode(credentials.credentials, settings.jwt_secret, algorithms=["HS256"])
        if claims.get("role") not in {"admin", "analyst", "viewer"}:
            raise ValueError("Invalid role")
        with psycopg.connect(**settings.database_connection_kwargs()) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT role FROM platform_users WHERE username = %s AND is_active = TRUE",
                    (claims["sub"],),
                )
                row = cursor.fetchone()
        if row is None or row[0] != claims["role"]:
            raise HTTPException(status_code=401, detail="Session expired or permissions changed")
        return {"username": claims["sub"], "role": row[0]}
    except HTTPException:
        raise
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")

def require_roles(*roles: str):
    def dependency(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
        return user
    return dependency
