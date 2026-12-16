"""Apply idempotent platform SQL migrations using the configured database connection."""
from pathlib import Path
import psycopg
from app.config import get_settings

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = [
    ROOT / "sql/platform/000_extensions.sql",
    ROOT / "sql/platform/001_auth.sql",
    ROOT / "sql/platform/002_knowledge.sql",
]
with psycopg.connect(**get_settings().database_connection_kwargs()) as connection:
    for migration in MIGRATIONS:
        sql = migration.read_text(encoding="utf-8")
        with connection.cursor() as cursor:
            cursor.execute(sql)
        print(f"Applied {migration.name}")
