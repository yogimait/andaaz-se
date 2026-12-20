"""Ask Dadi's Video Q&A agent grounded strictly in the stored AndaazRecipe."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
from dataclasses import dataclass
from typing import Coroutine, TypeVar

from pydantic import BaseModel, Field
from strands_amazon_nova import NovaAPIModel

from agent.tools import _resolve_nova_model_id

_T = TypeVar("_T")


class BedrockFailed(Exception):
    """Raised on any Amazon Nova API / model error (mapped to BEDROCK_FAILED by routes)."""


@dataclass
class Citation:
    timestamp_seconds: float
    frame_key: str
    quote: str


@dataclass
class AnswerResult:
    answer: str
    citations: list[Citation]


class _QACitationModel(BaseModel):
    timestamp_seconds: float = Field(
        description="Relevant timestamp in seconds from the recipe or its checkpoints"
    )
    frame_key: str = Field(
        description="Exact raw S3 frame key from the recipe (e.g. 'frames/{job_id}/t_42.jpg')"
    )
    quote: str = Field(
        description="Exact colloquial trigger, raw phrase, or visual description from the recipe"
    )


class _QAAnswerModel(BaseModel):
    answer: str = Field(
        description="Helpful, concise answer grounded strictly in the recipe and its visual checkpoints"
    )
    citations: list[_QACitationModel] = Field(
        default_factory=list,
        description="Supporting timestamps, frame_keys, and quotes from the recipe",
    )


def _run_coro(coro: Coroutine[object, object, _T]) -> _T:
    """Run an async coroutine safely from either sync code or an active event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


async def _invoke_qa_structured(
    model: NovaAPIModel,
    system_prompt: str,
    question: str,
) -> _QAAnswerModel | None:
    messages = [{"role": "user", "content": [{"text": question}]}]
    async for event in model.structured_output(
        _QAAnswerModel,
        messages,  # type: ignore[arg-type]
        system_prompt=system_prompt,
    ):
        if "output" in event:
            output = event["output"]
            return (
                output
                if isinstance(output, _QAAnswerModel)
                else _QAAnswerModel.model_validate(output)
            )
    return None


def answer(job_id: str, recipe: dict, question: str) -> AnswerResult:
    """Answer a cooking question grounded strictly in `recipe` and its frame keys."""
    recipe_json = json.dumps(recipe, indent=2, ensure_ascii=False)
    system_prompt = (
        'You are "Ask Dadi\'s Video", a helpful culinary assistant.\n'
        f"Answer the user's question for job_id='{job_id}' grounded STRICTLY in the recipe JSON below.\n"
        "Rules:\n"
        "- Use ONLY facts, quantities, timestamps, frame keys, and visual checkpoints present in the recipe JSON.\n"
        "- Do NOT use external web knowledge or invent new steps or ingredients.\n"
        "- Always cite matching `timestamp_seconds`, `frame_key` (starting with `frames/`), and `quote` from the recipe.\n\n"
        f"Recipe JSON:\n{recipe_json}"
    )

    try:
        model = NovaAPIModel(
            api_key=os.getenv("NOVA_API_KEY"),
            model_id=_resolve_nova_model_id(),
            params={"max_tokens": 1024, "temperature": 0.3},
        )
        parsed = _run_coro(_invoke_qa_structured(model, system_prompt, question))
        if parsed is None:
            raise BedrockFailed("QA agent returned empty structured output.")
    except BedrockFailed:
        raise
    except Exception as exc:  # noqa: BLE001
        raise BedrockFailed(f"Amazon Nova QA call failed: {exc}") from exc

    return AnswerResult(
        answer=parsed.answer,
        citations=[
            Citation(
                timestamp_seconds=c.timestamp_seconds,
                frame_key=c.frame_key,
                quote=c.quote,
            )
            for c in parsed.citations
        ],
    )
