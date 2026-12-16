from app.config import Settings


def test_local_defaults_do_not_require_aws():
    settings = Settings(_env_file=None)
    assert settings.environment == "local"
    assert settings.s3_bucket is None
    assert settings.aws_region is None
    assert settings.prediction_enabled is False


def test_nl2sql_defaults_match_curated_aggregate_dbt_marts():
    settings = Settings(_env_file=None)
    assert settings.nl2sql_schema == "analytics"
    assert set(settings.nl2sql_allowed_tables.split(",")) == {
        "mart_readmission_kpis",
        "mart_readmission_by_age",
        "mart_readmission_by_gender",
        "mart_readmission_by_race",
        "mart_readmission_by_length_of_stay",
    }
    assert "stg_diabetes_encounters" not in settings.nl2sql_allowed_tables
