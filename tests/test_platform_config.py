from app.config import Settings


def test_local_defaults_do_not_require_aws():
    settings = Settings(_env_file=None)
    assert settings.environment == "local"
    assert settings.s3_bucket is None
    assert settings.aws_region is None


def test_nl2sql_defaults_match_repository_dbt_models():
    settings = Settings(_env_file=None)
    assert settings.nl2sql_schema == "analytics"
    assert set(settings.nl2sql_allowed_tables.split(",")) == {
        "mart_readmission_kpis",
        "stg_diabetes_encounters",
    }
