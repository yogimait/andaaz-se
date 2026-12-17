"""Pipeline orchestration: state transitions and error translation.

Stub mode simulates the chain so the whole product runs without AWS.
Real mode calls Gauru's services and Udi's agent; signatures in
backend/docs/Integration-Contracts.md.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from config import get_settings
from models.job import AgentLog, JobState, TranscriptSegment
from services import job_store

MOCKS = Path(__file__).resolve().parents[1] / "mocks"

ERROR_CODES = {
    "TranscribeJobFailed": "TRANSCRIBE_FAILED",
    "TranscribeTimeout": "JOB_TIMEOUT",
    "AgentModelFailed": "BEDROCK_FAILED",
    "FFmpegFailed": "PIPELINE_FAILED",
}


def run(job_id: str) -> None:
    """Runs as a BackgroundTask. Never raises to the caller."""
    settings = get_settings()
    try:
        if settings.use_stubs:
            _run_stub(job_id, settings.stub_stage_delay_seconds)
        else:
            _run_real(job_id)
    except Exception as exc:  # noqa: BLE001 - translated into the job document
        _fail(job_id, exc)


def _fail(job_id: str, exc: Exception) -> None:
    document = job_store.get_document(job_id)
    if document.is_terminal:
        return
    job_store.set_status(
        job_id,
        JobState.FAILED,
        message=f"{type(exc).__name__}: {exc}"[:300],
        error={
            "code": ERROR_CODES.get(type(exc).__name__, "PIPELINE_FAILED"),
            "message": "Processing failed. Try another video.",
        },
    )


def _run_stub(job_id: str, delay: float) -> None:
    time.sleep(delay)
    job_store.set_status(job_id, JobState.TRANSCRIBING, "Transcript stored [stub]")
    time.sleep(delay)
    job_store.set_status(job_id, JobState.ANALYZING_VIDEO, "Aligning cues with keyframes [stub]")
    time.sleep(delay)

    running = json.loads((MOCKS / "mock_job_status.json").read_text(encoding="utf-8"))
    segments = [TranscriptSegment(**segment) for segment in running["raw_transcript"]]
    agent_logs = [AgentLog(tool=entry["tool"], detail=entry["detail"]) for entry in running["agent_logs"]]

    job_store.complete(
        job_id,
        _stub_recipe(job_id),
        segments,
        agent_logs,
        message="Recipe validated and stored [stub]",
    )


def _stub_recipe(job_id: str) -> dict:
    recipe = json.loads((MOCKS / "mock_recipe.json").read_text(encoding="utf-8"))
    rewritten = json.dumps(recipe).replace("frames/sample-gajar-halwa/", f"frames/{job_id}/")
    return json.loads(rewritten)


def _run_real(job_id: str) -> None:
    from agent import orchestrator
    from services import ffmpeg_service, transcribe_service

    document = job_store.get_document(job_id)
    if not document.s3_key:
        raise ValueError("job document has no s3_key")

    media_format = (Path(document.s3_key).suffix or ".mp4").lstrip(".")
    result = transcribe_service.transcribe(job_id, document.s3_key, media_format=media_format)
    job_store.set_status(
        job_id,
        JobState.TRANSCRIBING,
        f"Transcript stored, {len(result.segments)} segments",
    )
    job_store.set_status(job_id, JobState.ANALYZING_VIDEO, "Extracting window frames and grounding cues")

    try:
        video_path = ffmpeg_service.download_source(job_id)
        recipe_result = orchestrator.run_recipe_extraction(job_id, result.segments, video_path)
        job_store.complete(job_id, recipe_result.recipe, result.segments, recipe_result.agent_logs)
    finally:
        ffmpeg_service.cleanup(job_id)
