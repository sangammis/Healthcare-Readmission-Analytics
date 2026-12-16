"""Small database boundary; no cloud SDK is required for local operation."""
import psycopg
from app.config import get_settings

def check_database() -> None:
    with psycopg.connect(**get_settings().database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()

def enable_pgvector() -> None:
    """Run only during controlled database bootstrap with a migration owner."""
    with psycopg.connect(**get_settings().database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
