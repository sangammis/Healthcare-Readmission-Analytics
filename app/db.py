"""Runtime database readiness and explicitly controlled bootstrap helpers."""
import psycopg
from app.config import get_settings

MARTS = (
    "mart_readmission_kpis", "mart_readmission_by_age", "mart_readmission_by_gender",
    "mart_readmission_by_race", "mart_readmission_by_length_of_stay", "mart_readmission_overall",
)


def check_database() -> None:
    settings = get_settings()
    settings.signing_key()
    with psycopg.connect(**settings.api_database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_user, rolsuper, rolcreatedb, rolcreaterole "
                           "FROM pg_roles WHERE rolname=current_user")
            row = cursor.fetchone()
            if not row or row[0] != "healthcare_api" or any(row[1:]):
                raise RuntimeError("Restricted API identity required")
            cursor.execute("SELECT username, password_hash, role, is_active FROM public.platform_users LIMIT 0")
            if settings.enable_rag:
                cursor.execute("SELECT chunk_id, source_name, chunk_index, content, embedding, search_vector "
                               "FROM public.knowledge_chunks LIMIT 0")
            for table in MARTS:
                cursor.execute(f"SELECT * FROM analytics.{table} LIMIT 0")


def enable_pgvector() -> None:
    """Operator-only bootstrap; requires explicitly configured operator credentials."""
    with psycopg.connect(**get_settings().database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
