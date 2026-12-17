"""Local-only routes used while USE_STUBS is on.

They stand in for S3: upload sink, video file, placeholder frames.
Never mounted in real mode, and hidden from /docs.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response

from core.errors import AppError
from core.response import ok
from services import job_store, media

router = APIRouter(tags=["dev"], include_in_schema=False)


@router.put("/api/dev/uploads/{job_id}")
async def upload(job_id: str, request: Request):
    document = job_store.get_document(job_id)
    extension = Path(document.s3_key or "").suffix or ".mp4"
    body = await request.body()
    media.save_dev_upload(job_id, extension, body)
    return ok({"uploaded": True, "bytes": len(body)})


@router.get("/api/dev/media/{job_id}")
async def video(job_id: str):
    path = media.dev_upload_path(job_id)
    if path is None:
        raise AppError("MEDIA_NOT_FOUND", details={"job_id": job_id})
    return FileResponse(path)


@router.get("/api/dev/frames/{job_id}/{filename}")
async def frame(job_id: str, filename: str):
    return Response(content=media.STUB_FRAME, media_type="image/jpeg")
