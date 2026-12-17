"""GET /api/samples - pre-baked demo jobs.

Stub mode: seeds two completed jobs from mocks in memory.
Real mode: lists only pre-baked sample documents that exist and are COMPLETED
in storage (written by the AWS lane during prep), omitting missing ones.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter

from config import get_settings
from core.errors import AppError
from core.response import ok
from models.job import AgentLog, JobState, TranscriptSegment
from services import job_store, media

router = APIRouter(tags=["samples"])

MOCKS = Path(__file__).resolve().parents[2] / "mocks"

SAMPLES = [
    {
        "job_id": "sample-gajar-halwa",
        "title": "Gajar ka Halwa",
        "description": "Dadi's winter classic",
        "duration_seconds": 96,
        "language": "hi-IN",
    },
    {
        "job_id": "sample-masala-chai",
        "title": "Masala Chai",
        "description": "Winter morning chai",
        "duration_seconds": 88,
        "language": "hi-IN",
    },
]


@router.get("/api/samples", summary="List pre-baked demo jobs")
async def list_samples():
    use_stubs = get_settings().use_stubs
    if use_stubs:
        _seed_stub_samples()

    entries = []
    for sample in SAMPLES:
        if not use_stubs:
            try:
                document = job_store.get_document(sample["job_id"])
            except AppError:
                continue
            if document.status is not JobState.COMPLETED:
                continue

        entries.append(
            {
                **sample,
                "status": JobState.COMPLETED.value,
                "thumbnail_url": media.frame_url(sample["job_id"], f"frames/{sample['job_id']}/t_8.jpg"),
            }
        )
    return ok(entries)


def _seed_stub_samples() -> None:
    """Create any missing stub sample documents. Never called in real mode."""
    for sample in SAMPLES:
        try:
            job_store.get_document(sample["job_id"])
            continue
        except AppError:
            pass

        job_store.create(sample["job_id"], f"raw/{sample['job_id']}.mp4")
        running = json.loads((MOCKS / "mock_job_status.json").read_text(encoding="utf-8"))
        job_store.complete(
            sample["job_id"],
            _stub_recipe(sample),
            [TranscriptSegment(**segment) for segment in running["raw_transcript"]],
            [AgentLog(tool=entry["tool"], detail=entry["detail"]) for entry in running["agent_logs"]],
            message="Sample pre-baked",
        )


def _stub_recipe(sample: dict) -> dict:
    recipe = json.loads((MOCKS / "mock_recipe.json").read_text(encoding="utf-8"))
    rewritten = json.dumps(recipe).replace("frames/sample-gajar-halwa/", f"frames/{sample['job_id']}/")
    recipe = json.loads(rewritten)
    recipe["recipe_title"] = sample["title"]
    return recipe
