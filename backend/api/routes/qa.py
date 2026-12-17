"""POST /api/recipes/{job_id}/ask"""

from __future__ import annotations

from fastapi import APIRouter

from config import get_settings
from core.errors import AppError
from core.response import ok
from models.api import AskRequest
from models.job import JobState
from services import job_store, media

router = APIRouter(tags=["qa"])


@router.post("/api/recipes/{job_id}/ask", summary="Ask a grounded question about a finished recipe")
async def ask(job_id: str, body: AskRequest):
    document = job_store.get_document(job_id)
    if document.status is not JobState.COMPLETED or not document.recipe:
        raise AppError(
            "JOB_NOT_READY",
            details={"job_id": job_id, "status": document.status.value},
        )

    if get_settings().use_stubs:
        return ok(_stub_answer(job_id, document.recipe, body.question))

    from agent import qa_agent

    try:
        result = qa_agent.answer(job_id, document.recipe, body.question)
    except Exception as exc:  # noqa: BLE001 - any QA failure maps to a registered code
        raise AppError(
            "BEDROCK_FAILED",
            message="Could not answer the question right now.",
            details={"error": type(exc).__name__},
        ) from exc
    return ok(
        {
            "answer": result.answer,
            "citations": [
                {
                    "timestamp_seconds": citation.timestamp_seconds,
                    "frame_url": media.frame_url(job_id, citation.frame_key),
                    "quote": citation.quote,
                }
                for citation in result.citations
            ],
        }
    )


def _stub_answer(job_id: str, recipe: dict, question: str) -> dict:
    checkpoint = recipe["steps"][0]["checkpoints"][0]
    minutes, seconds = divmod(int(checkpoint["timestamp_seconds"]), 60)
    return {
        "answer": (
            f"At {minutes:02d}:{seconds:02d} the video shows {checkpoint['state_description']}. "
            f"Use that as your doneness check before moving on. (stub answer for: {question})"
        ),
        "citations": [
            {
                "timestamp_seconds": checkpoint["timestamp_seconds"],
                "frame_url": media.frame_url(job_id, checkpoint["frame_key"]),
                "quote": checkpoint["colloquial_trigger"],
            }
        ],
    }
