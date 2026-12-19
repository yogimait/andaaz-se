"""Amazon S3 media helpers (presigned URLs, HeadObject, binary upload/download).

JSON job-document persistence lives in services/job_store.py, not here.
See backend/docs/Integration-Contracts.md.
"""

from __future__ import annotations

from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from config import get_settings

_NOT_FOUND_CODES = frozenset({"404", "NoSuchKey", "NotFound"})


def _client():
    settings = get_settings()
    return boto3.client(
        "s3",
        region_name=settings.aws_region,
        config=Config(signature_version="s3v4"),
    )


def presign_put(key: str, content_type: str, expires_in: int = 900) -> str:
    """Return a short-lived presigned PUT URL bound to Content-Type."""
    bucket = get_settings().s3_bucket
    return _client().generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": bucket,
            "Key": key,
            "ContentType": content_type,
        },
        ExpiresIn=expires_in,
    )


def presign_get(key: str, expires_in: int = 900) -> str:
    """Return a short-lived presigned GET URL for a private S3 object."""
    bucket = get_settings().s3_bucket
    return _client().generate_presigned_url(
        ClientMethod="get_object",
        Params={
            "Bucket": bucket,
            "Key": key,
        },
        ExpiresIn=expires_in,
    )


def object_exists(key: str) -> bool:
    """Check whether key exists in S3 via HeadObject.

    Returns False on 404/NoSuchKey/NotFound and re-raises all other S3 errors.
    Requires s3:ListBucket on the bucket so missing keys return 404, not 403.
    """
    if not key:
        return False
    bucket = get_settings().s3_bucket
    try:
        _client().head_object(Bucket=bucket, Key=key)
        return True
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if code in _NOT_FOUND_CODES or status == 404:
            return False
        raise


def upload_file(local_path: Path, key: str, content_type: str) -> str:
    """Upload a local file to S3 and return its key."""
    path = Path(local_path)
    bucket = get_settings().s3_bucket
    _client().upload_file(
        Filename=str(path),
        Bucket=bucket,
        Key=key,
        ExtraArgs={"ContentType": content_type},
    )
    return key


def download_file(key: str, local_path: Path) -> Path:
    """Download an S3 object to local_path (creating parent dirs) and return it."""
    path = Path(local_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    bucket = get_settings().s3_bucket
    _client().download_file(
        Bucket=bucket,
        Key=key,
        Filename=str(path),
    )
    return path
