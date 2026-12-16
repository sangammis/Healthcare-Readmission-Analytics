"""Optional S3 object storage; local development needs no AWS credentials."""
from __future__ import annotations
from pathlib import Path
from app.config import get_settings

def _client():
    import boto3
    settings = get_settings()
    if not settings.s3_bucket:
        raise RuntimeError("S3 storage is not configured for this environment")
    return boto3.client("s3", region_name=settings.aws_region)

def upload_file(local_path: str | Path, key: str) -> str:
    if not key.startswith(("datasets/", "models/", "knowledge/")):
        raise ValueError("S3 key must use an approved datasets/, models/ or knowledge/ prefix")
    settings = get_settings()
    _client().upload_file(str(local_path), settings.s3_bucket, key)
    return f"s3://{settings.s3_bucket}/{key}"

def download_file(key: str, destination: str | Path) -> Path:
    if not key.startswith(("datasets/", "models/", "knowledge/")):
        raise ValueError("S3 key must use an approved datasets/, models/ or knowledge/ prefix")
    settings = get_settings()
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    _client().download_file(settings.s3_bucket, key, str(target))
    return target
