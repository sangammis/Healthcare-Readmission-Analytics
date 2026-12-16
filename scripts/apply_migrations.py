"""Apply ordered, version-tracked platform SQL migrations."""
from pathlib import Path
import sys

import psycopg

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = [
    ROOT / "sql/platform/000_extensions.sql",
    ROOT / "sql/platform/001_auth.sql",
    ROOT / "sql/platform/002_knowledge.sql",
    ROOT / "sql/platform/003_nl2sql_role.sql",
]

with psycopg.connect(**get_settings().database_connection_kwargs()) as connection:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS platform_schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
    for migration in MIGRATIONS:
        version = migration.name
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM platform_schema_migrations WHERE version = %s",
                (version,),
            )
            if cursor.fetchone():
                print(f"Skipped already-applied {version}")
                continue
            cursor.execute(migration.read_text(encoding="utf-8"))
            cursor.execute(
                "INSERT INTO platform_schema_migrations (version) VALUES (%s)",
                (version,),
            )
        print(f"Applied {version}")

print("Platform migrations are up to date.")
