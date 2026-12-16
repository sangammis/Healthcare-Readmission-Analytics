"""Create a local platform user. Run from the repository root."""
import argparse
from getpass import getpass
from pathlib import Path
import sys

import psycopg

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.auth import hash_password
from app.config import get_settings

parser = argparse.ArgumentParser()
parser.add_argument("--username", required=True)
parser.add_argument("--role", choices=["admin", "analyst", "viewer"], default="analyst")
args = parser.parse_args()
password = getpass("Password (minimum 12 characters): ")
encoded = hash_password(password)
with psycopg.connect(**get_settings().database_connection_kwargs()) as connection:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO platform_users (username, password_hash, role) VALUES (%s, %s, %s) "
            "ON CONFLICT (username) DO UPDATE SET password_hash = EXCLUDED.password_hash, "
            "role = EXCLUDED.role, is_active = TRUE",
            (args.username, encoded, args.role),
        )
print(f"Created or updated user {args.username!r} with role {args.role!r}.")
