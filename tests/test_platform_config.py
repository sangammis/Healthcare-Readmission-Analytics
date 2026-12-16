from app.config import Settings

def test_local_defaults_do_not_require_aws():
    settings = Settings(_env_file=None)
    assert settings.environment == "local"
    assert settings.s3_bucket is None
    assert settings.aws_region is None
