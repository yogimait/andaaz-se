"""Ask Dadi's Video Q&A agent grounded strictly in the stored AndaazRecipe."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

from pydantic import BaseModel, Field
from strands import Agent
from strands_amazon_nova import NovaAPIModel

from agent.tools import _resolve_nova_model_id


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
            params={"max_tokens": 500, "temperature": 0.3},
        )
        agent = Agent(model=model, system_prompt=system_prompt)
        result = agent(question, structured_output_model=_QAAnswerModel)
        structured = getattr(result, "structured_output", None)
        if structured is None:
            raise BedrockFailed("QA agent returned empty structured output.")
        parsed = (
            structured
            if isinstance(structured, _QAAnswerModel)
            else _QAAnswerModel.model_validate(structured)
        )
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
