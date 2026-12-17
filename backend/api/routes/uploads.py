"""POST /api/uploads/presign"""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from config import get_settings
from core.errors import AppError
from core.response import ok
from models.api import PresignRequest
from services import job_store, media

router = APIRouter(tags=["uploads"])


@router.post("/api/uploads/presign", summary="Issue a job_id and an S3 upload URL")
async def presign(body: PresignRequest):
    settings = get_settings()

    if body.content_type not in media.CONTENT_TYPES:
        raise AppError("UNSUPPORTED_MEDIA_TYPE", details={"content_type": body.content_type})

    if body.size_bytes > settings.max_upload_mb * 1024 * 1024:
        raise AppError("FILE_TOO_LARGE", details={"max_mb": settings.max_upload_mb})

    job_id = str(uuid.uuid4())
    key = media.s3_key(job_id, body.content_type)
    job_store.create(job_id, key)

    if settings.use_stubs:
        upload_url = f"/api/dev/uploads/{job_id}"
    else:
        from services import s3_service

        upload_url = s3_service.presign_put(key, body.content_type, settings.presign_expires_seconds)

    return ok(
        {
            "job_id": job_id,
            "s3_key": key,
            "upload_url": upload_url,
            "method": "PUT",
            "headers": {"Content-Type": body.content_type},
            "expires_in": settings.presign_expires_seconds,
        }
    )
