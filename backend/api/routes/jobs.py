"""POST /api/jobs/{job_id}/process and GET /api/jobs/{job_id}"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks

from core.errors import AppError
from core.response import ok
from models.job import JobDocument, JobState
from services import job_store, media, pipeline

router = APIRouter(tags=["jobs"])


@router.post("/api/jobs/{job_id}/process", status_code=202, summary="Start the processing pipeline")
async def process(job_id: str, background_tasks: BackgroundTasks):
    document = job_store.get_document(job_id)

    # Idempotent: a running or finished job is returned, not restarted.
    if document.status is not JobState.QUEUED:
        return ok(_summary(document), status_code=202)

    if not media.source_exists(document):
        raise AppError("MEDIA_NOT_FOUND", details={"job_id": job_id})

    document = job_store.set_status(job_id, JobState.TRANSCRIBING, "Transcribe job started (hi-IN, en-US)")
    background_tasks.add_task(pipeline.run, job_id)
    return ok(_summary(document), status_code=202)


@router.get("/api/jobs/{job_id}", summary="Poll the job document")
async def get_job(job_id: str):
    document = job_store.fail_if_stale(job_id)
    data = document.model_dump(mode="json")
    data["video_url"] = media.video_url(document)
    if data["recipe"]:
        _add_frame_urls(job_id, data["recipe"])
    return ok(data)


def _summary(document: JobDocument) -> dict:
    return {"job_id": document.job_id, "status": document.status.value, "progress": document.progress}


def _add_frame_urls(job_id: str, recipe: dict) -> None:
    for ingredient in recipe.get("ingredients", []):
        key = ingredient.get("visual_evidence_frame_key")
        ingredient["visual_evidence_frame_url"] = media.frame_url(job_id, key) if key else None
    for step in recipe.get("steps", []):
        for checkpoint in step.get("checkpoints", []):
            key = checkpoint.get("frame_key")
            checkpoint["frame_url"] = media.frame_url(job_id, key) if key else None
