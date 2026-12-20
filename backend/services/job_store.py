"""Job document persistence at recipes/{job_id}.json.

One document per job: status while running, recipe + transcript + agent logs
when complete. Production talks to S3; tests and stub mode use MemoryStore.
One writer per job, so read-modify-write is safe. See backend/docs/Data-Model.md.
"""

from __future__ import annotations

import json
from datetime import timedelta, timezone
from typing import Any, Protocol

from config import get_settings
from core.errors import AppError
from models.job import (
    STATE_PROGRESS,
    AgentLog,
    JobDocument,
    JobState,
    StageLog,
    TranscriptSegment,
    utcnow,
)

DOC_KEY = "recipes/{job_id}.json"


class JsonStore(Protocol):
    def get_json(self, key: str) -> dict[str, Any] | None: ...

    def put_json(self, key: str, data: dict[str, Any]) -> None: ...


class MemoryStore:
    """In-process store for tests and USE_STUBS mode."""

    def __init__(self) -> None:
        self.objects: dict[str, dict[str, Any]] = {}

    def get_json(self, key: str) -> dict[str, Any] | None:
        return self.objects.get(key)

    def put_json(self, key: str, data: dict[str, Any]) -> None:
        self.objects[key] = data


class S3Store:
    """Minimal JSON object I/O. Presigning and media helpers stay in s3_service.

    Requires s3:ListBucket on the bucket: without it a missing key returns 403
    AccessDenied, not NoSuchKey, and a normal miss looks like a permission error.
    """

    def __init__(self) -> None:
        import boto3

        settings = get_settings()
        self._bucket = settings.s3_bucket
        self._client = boto3.client("s3", region_name=settings.aws_region)

    def get_json(self, key: str) -> dict[str, Any] | None:
        from botocore.exceptions import ClientError

        try:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"NoSuchKey", "404"}:
                return None
            raise
        return json.loads(response["Body"].read())

    def put_json(self, key: str, data: dict[str, Any]) -> None:
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=json.dumps(data).encode("utf-8"),
            ContentType="application/json",
        )


_store: JsonStore | None = None


def configure(store: JsonStore) -> None:
    """Swap the backend. Tests and local stub runs use MemoryStore."""
    global _store
    _store = store


def _current_store() -> JsonStore:
    global _store
    if _store is None:
        _store = MemoryStore() if get_settings().use_stubs else S3Store()
    return _store


def _read(job_id: str) -> JobDocument | None:
    raw = _current_store().get_json(DOC_KEY.format(job_id=job_id))
    return JobDocument.model_validate(raw) if raw else None


def _write(doc: JobDocument) -> None:
    _current_store().put_json(
        DOC_KEY.format(job_id=doc.job_id),
        doc.model_dump(mode="json"),
    )


def create(job_id: str, s3_key: str | None = None) -> JobDocument:
    """Create a QUEUED document, or return the existing one (idempotent)."""
    existing = _read(job_id)
    if existing is not None:
        return existing
    doc = JobDocument(job_id=job_id, s3_key=s3_key)
    doc.stage_logs.append(StageLog(status=JobState.QUEUED, message="Upload slot issued"))
    _write(doc)
    return doc


def get_document(job_id: str) -> JobDocument:
    doc = _read(job_id)
    if doc is None:
        raise AppError("JOB_NOT_FOUND", details={"job_id": job_id})
    return doc


def set_status(
    job_id: str,
    status: JobState,
    message: str = "",
    error: dict[str, str] | None = None,
) -> JobDocument:
    """Advance the job and append a log entry. Terminal jobs cannot advance."""
    doc = get_document(job_id)
    if doc.is_terminal:
        raise ValueError(f"job {job_id} is already {doc.status.value}")

    doc.status = status
    if status is JobState.FAILED:
        doc.error = error or {"code": "PIPELINE_FAILED", "message": "Pipeline failed."}
    else:
        doc.progress = STATE_PROGRESS[status]
    doc.stage_logs.append(StageLog(status=status, message=message))
    doc.updated_at = utcnow()
    _write(doc)
    return doc


def complete(
    job_id: str,
    recipe: dict[str, Any],
    raw_transcript: list[TranscriptSegment] | None = None,
    agent_logs: list[AgentLog] | None = None,
    message: str = "Recipe validated and stored",
) -> JobDocument:
    """Attach the recipe, transcript and agent trace, then mark COMPLETED."""
    doc = get_document(job_id)
    if doc.is_terminal:
        raise ValueError(f"job {job_id} is already {doc.status.value}")

    doc.recipe = recipe
    doc.raw_transcript = raw_transcript
    doc.agent_logs = agent_logs or []
    doc.status = JobState.COMPLETED
    doc.progress = STATE_PROGRESS[JobState.COMPLETED]
    doc.stage_logs.append(StageLog(status=JobState.COMPLETED, message=message))
    doc.updated_at = utcnow()
    _write(doc)
    return doc


def get_recipe(job_id: str) -> dict[str, Any]:
    recipe = get_document(job_id).recipe
    if recipe is None:
        raise AppError("JOB_NOT_READY", details={"job_id": job_id})
    return recipe


def fail_if_stale(job_id: str, timeout_seconds: int | None = None) -> JobDocument:
    """Mark a non-terminal job FAILED once it has not moved for too long.

    Guards the BackgroundTasks shortcut: a restart mid-job leaves no worker.
    """
    doc = get_document(job_id)
    if doc.is_terminal:
        return doc

    timeout = timeout_seconds if timeout_seconds is not None else get_settings().job_timeout_seconds
    updated_at = doc.updated_at
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    if utcnow() - updated_at <= timedelta(seconds=timeout):
        return doc

    return set_status(
        job_id,
        JobState.FAILED,
        message=f"No progress for {timeout}s",
        error={"code": "JOB_TIMEOUT", "message": "The job stopped making progress."},
    )
