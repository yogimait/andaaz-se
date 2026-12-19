"""Strands Agent orchestrator for Andaaz Se using the direct Amazon Nova API."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError
from strands import Agent
from strands_amazon_nova import NovaAPIModel

from agent.tools import _resolve_nova_model_id, create_agent_tools
from models.job import AgentLog, TranscriptSegment
from models.recipe import AndaazRecipe


class AgentModelFailed(Exception):
    """Raised when Amazon Nova API / strands-amazon-nova fails."""


class AgentOutputInvalid(Exception):
    """Raised when structured output fails Pydantic validation after retries."""


@dataclass
class RecipeResult:
    recipe: dict
    agent_logs: list[AgentLog]


ORCHESTRATOR_SYSTEM_PROMPT = """You are Andaaz Se's culinary AI orchestrator. Convert a raw Hinglish cooking video into a structured, beginner-friendly `AndaazRecipe`.

Follow these workflow rules:
1. Call `get_timestamped_transcript` first to inspect all spoken segments.
2. Identify every ingredient (especially vague cues like "thoda sa", "itna", "andaze se", "chutki bhar", "mutthi bhar") and every visual doneness checkpoint ("rang badal jaye", "sookh jaye", "ghee chhod de", "kacchapan chala jaye").
3. For each cue, choose tense direction strictly as `"past"`, `"future"`, or `"vague"`, then call `extract_window_frames(center_seconds=..., direction=..., count=6)`.
4. Call `inspect_frames_with_nova(frame_keys=..., spoken_text=..., spoken_ts=..., question=...)` on the returned frame keys.
5. Synthesize a complete `AndaazRecipe` matching the exact schema:
   - Every `estimated_metric_value` must be a numeric float in `metric_unit` (e.g. `g` or `ml`), never a vague string.
   - Every `confidence_score` must be between `0.0` and `1.0` (use lower scores like `0.4`–`0.6` when obscured or uncertain).
   - Every `visual_evidence_frame_key` and `frame_key` must be an exact key returned by `extract_window_frames` (starting with `frames/{job_id}/`).
   - Include `raw_transcript_comparison` contrasting raw Hinglish utterances with normalized instructions.
"""


def run_recipe_extraction(
    job_id: str,
    transcript: list[TranscriptSegment],
    video_path: Path,
) -> RecipeResult:
    """Run the Strands + Amazon Nova orchestrator and return a validated `RecipeResult`."""
    agent_logs: list[AgentLog] = []
    tools = create_agent_tools(
        job_id=job_id,
        transcript=transcript,
        video_path=video_path,
        agent_logs=agent_logs,
    )

    try:
        model = NovaAPIModel(
            api_key=os.getenv("NOVA_API_KEY"),
            model_id=_resolve_nova_model_id(),
            params={"max_tokens": 3000, "temperature": 0.2},
        )
        agent = Agent(
            model=model,
            tools=tools,
            system_prompt=ORCHESTRATOR_SYSTEM_PROMPT,
        )
    except Exception as exc:  # noqa: BLE001
        raise AgentModelFailed(f"Failed to initialize NovaAPIModel agent: {exc}") from exc

    prompt = (
        f"Process cooking video job_id='{job_id}' and build the complete beginner-friendly "
        "AndaazRecipe using the available tools."
    )

    last_validation_error: Exception | None = None
    for attempt in range(2):
        try:
            call_prompt = (
                prompt
                if attempt == 0
                else f"{prompt} Ensure the output strictly conforms to the AndaazRecipe JSON schema."
            )
            result = agent(call_prompt, structured_output_model=AndaazRecipe)
        except Exception as exc:  # noqa: BLE001
            raise AgentModelFailed(f"Amazon Nova model call failed: {exc}") from exc

        structured = getattr(result, "structured_output", None)
        if structured is None:
            last_validation_error = ValueError("Agent returned empty structured_output.")
            continue

        try:
            validated = (
                structured
                if isinstance(structured, AndaazRecipe)
                else AndaazRecipe.model_validate(structured)
            )
            return RecipeResult(
                recipe=validated.model_dump(),
                agent_logs=agent_logs,
            )
        except ValidationError as exc:
            last_validation_error = exc

    raise AgentOutputInvalid(
        f"Structured output failed AndaazRecipe validation after retries: {last_validation_error}"
    )
