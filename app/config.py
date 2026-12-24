"""Environment-driven settings shared by local and AWS deployments."""
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Healthcare Readmission Intelligence Platform"
    environment: str = "local"
    log_level: str = "INFO"
    database_url: str | None = None
    db_host: str | None = None
    db_port: int = 5432
    db_name: str = "healthcare"
    db_user: str | None = None
    db_password: str | None = None
    operator_db_password_file: str | None = None
    aws_region: str | None = None
    s3_bucket: str | None = None
    api_base_url: str = "http://api:8000"
    model_provider: str = "ollama"
    ollama_base_url: str = "http://ollama:11434"
    model_name: str = "qwen2.5:3b"
    ollama_num_ctx: int = Field(default=2048, ge=512, le=2048)
    ollama_num_predict: int = Field(default=256, ge=1, le=512)
    ollama_keep_alive_seconds: int = Field(default=60, ge=0, le=300)
    ollama_connect_timeout_seconds: int = Field(default=5, ge=1, le=30)
    ollama_read_timeout_seconds: int = Field(default=120, ge=10, le=300)
    jwt_secret_file: str | None = None
    api_db_password_file: str | None = None
    query_db_password_file: str | None = None
    auth_token_minutes: int = Field(default=60, ge=1, le=60)
    enable_nl2sql: bool = False
    enable_rag: bool = False
    enable_reranker: bool = False
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    prediction_enabled: bool = False
    model_artifact_path: str = "reports/best_readmission_model.joblib"
    # These defaults correspond to the actual dbt models in this repository.
    nl2sql_schema: str = "analytics"
    nl2sql_allowed_tables: str = "mart_readmission_kpis,mart_readmission_by_age,mart_readmission_by_gender,mart_readmission_by_race,mart_readmission_by_length_of_stay"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    def database_connection_kwargs(self) -> dict[str, object]:
        if self.database_url:
            return {"conninfo": self.database_url, "connect_timeout": 3}
        password = read_private_secret(self.operator_db_password_file) if self.operator_db_password_file else self.db_password
        if not all([self.db_host, self.db_user, password]):
            raise RuntimeError("Database configuration is incomplete")
        return {
            "host": self.db_host,
            "port": self.db_port,
            "dbname": self.db_name,
            "user": self.db_user,
            "password": password,
            "connect_timeout": 3,
            "sslmode": "require" if self.environment == "aws" else "prefer",
        }


    def signing_key(self) -> str:
        key = read_private_secret(self.jwt_secret_file)
        if len(key.encode("utf-8")) < 32:
            raise RuntimeError("Authentication signing key is too short")
        return key

    def api_database_connection_kwargs(self) -> dict[str, object]:
        return self._restricted_connection("healthcare_api", self.api_db_password_file)

    def query_database_connection_kwargs(self) -> dict[str, object]:
        return self._restricted_connection("healthcare_query", self.query_db_password_file)

    def _restricted_connection(self, role: str, path: str | None) -> dict[str, object]:
        if not self.db_host:
            raise RuntimeError("Restricted database configuration is incomplete")
        return {
            "host": self.db_host, "port": self.db_port, "dbname": self.db_name,
            "user": role, "password": read_private_secret(path), "connect_timeout": 3,
            "sslmode": "require" if self.environment == "aws" else "prefer",
            "options": "-c search_path=pg_catalog,public",
        }


def read_private_secret(path: str | None) -> str:
    if not path:
        raise RuntimeError("Required private secret is unavailable")
    try:
        from pathlib import Path
        value = Path(path).read_text(encoding="utf-8").rstrip("\r\n")
    except (OSError, UnicodeError):
        raise RuntimeError("Required private secret is unavailable") from None
    if not value or "\n" in value or "\r" in value:
        raise RuntimeError("Required private secret is invalid")
    return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
