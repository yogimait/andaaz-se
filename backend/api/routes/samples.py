"""GET /api/samples - pre-baked demo jobs."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter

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
    _seed()
    return ok(
        [
            {
                **sample,
                "status": JobState.COMPLETED.value,
                "thumbnail_url": media.frame_url(sample["job_id"], f"frames/{sample['job_id']}/t_8.jpg"),
            }
            for sample in SAMPLES
        ]
    )


def _seed() -> None:
    """Create any missing sample documents. Idempotent and AWS-free."""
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
            _recipe(sample),
            [TranscriptSegment(**segment) for segment in running["raw_transcript"]],
            [AgentLog(tool=entry["tool"], detail=entry["detail"]) for entry in running["agent_logs"]],
            message="Sample pre-baked",
        )


def _recipe(sample: dict) -> dict:
    recipe = json.loads((MOCKS / "mock_recipe.json").read_text(encoding="utf-8"))
    rewritten = json.dumps(recipe).replace("frames/sample-gajar-halwa/", f"frames/{sample['job_id']}/")
    recipe = json.loads(rewritten)
    recipe["recipe_title"] = sample["title"]
    return recipe
