"""Environment-driven settings shared by local and AWS deployments."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Healthcare Readmission Intelligence Platform"
    environment: str = "local"
    log_level: str = "INFO"
    database_url: str | None = None
    db_host: str | None = None
    db_port: int = 5432
    db_name: str = "healthcare"
    db_user: str = "healthcare_app"
    db_password: str | None = None
    aws_region: str | None = None
    s3_bucket: str | None = None
    api_base_url: str = "http://api:8000"
    model_provider: str = "ollama"
    ollama_base_url: str = "http://ollama:11434"
    model_name: str = "qwen2.5:3b"
    jwt_secret: str | None = None
    auth_token_minutes: int = 60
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
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    def database_connection_kwargs(self) -> dict[str, object]:
        if self.database_url:
            return {"conninfo": self.database_url, "connect_timeout": 3}
        if not all([self.db_host, self.db_password]):
            raise RuntimeError("Database configuration is incomplete")
        return {
            "host": self.db_host,
            "port": self.db_port,
            "dbname": self.db_name,
            "user": self.db_user,
            "password": self.db_password,
            "connect_timeout": 3,
            "sslmode": "require" if self.environment == "aws" else "prefer",
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
