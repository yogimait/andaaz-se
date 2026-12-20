"""Media keys, URLs and the local dev sink used while USE_STUBS is on.

Real mode signs S3 URLs through Gauru's s3_service. Stub mode serves the
upload, video and frame bytes from this process so the whole flow works
without AWS. See backend/docs/API.md, "Stub mode".
"""

from __future__ import annotations

import base64
from contextvars import ContextVar
from pathlib import Path

from config import get_settings
from models.job import JobDocument

# Set per request from Request.base_url so stub URLs are absolute, like S3's.
_base_url: ContextVar[str] = ContextVar("base_url", default="")


def set_request_base_url(url: str) -> None:
    _base_url.set(url.rstrip("/"))


def _absolute(path: str) -> str:
    base = _base_url.get()
    return f"{base}{path}" if base else path


def dev_upload_url(job_id: str) -> str:
    return _absolute(f"/api/dev/uploads/{job_id}")

CONTENT_TYPES: dict[str, str] = {
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
}

DEV_UPLOAD_DIR = Path("tmp/uploads")

# 16x16 warm grey JPEG, used only as a stub frame so <img> wiring is testable.
STUB_FRAME = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//2wBDAQ4ODhMREyYVFSZPNS01T09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0//wAARCAAQABADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDWoooqSj//2Q=="
)


def s3_key(job_id: str, content_type: str) -> str:
    return f"raw/{job_id}{CONTENT_TYPES[content_type]}"


def save_dev_upload(job_id: str, extension: str, body: bytes) -> Path:
    DEV_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = DEV_UPLOAD_DIR / f"{job_id}{extension}"
    path.write_bytes(body)
    return path


def dev_upload_path(job_id: str) -> Path | None:
    for extension in CONTENT_TYPES.values():
        path = DEV_UPLOAD_DIR / f"{job_id}{extension}"
        if path.exists():
            return path
    return None


def source_exists(doc: JobDocument) -> bool:
    if get_settings().use_stubs:
        return dev_upload_path(doc.job_id) is not None
    from services import s3_service

    return s3_service.object_exists(doc.s3_key or "")


def video_url(doc: JobDocument) -> str | None:
    if get_settings().use_stubs:
        path = dev_upload_path(doc.job_id)
        return _absolute(f"/api/dev/media/{doc.job_id}") if path else None
    from services import s3_service

    return s3_service.presign_get(doc.s3_key) if doc.s3_key else None


def frame_url(job_id: str, frame_key: str) -> str | None:
    if not frame_key.startswith(f"frames/{job_id}/"):
        return None
    if get_settings().use_stubs:
        return _absolute(f"/api/dev/frames/{job_id}/{frame_key.rsplit('/', 1)[-1]}")
    from services import s3_service

    return s3_service.presign_get(frame_key)
