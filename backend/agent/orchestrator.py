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


ORCHESTRATOR_SYSTEM_PROMPT = """You are Andaaz Se's culinary AI orchestrator. Convert a raw Hinglish/Hindi/English cooking video into a structured, beginner-friendly `AndaazRecipe`.

Follow these exact workflow steps:
1. Call `get_timestamped_transcript` to read all spoken segments.
2. Identify the key vague ingredient quantities and visual doneness checkpoints (focus on the 4–8 most important cues so total runtime stays fast and well inside the job timeout).
3. Classify speech-to-action lag direction for each cue:
   - Past tense ("daal diya", "डाल दिया", "ban gaya") -> `direction="past"`
   - Future tense ("ab daalenge", "अब डालेंगे") -> `direction="future"`
   - Present / vague ("thoda sa", "dekho aisa", "थोड़ा सा") -> `direction="vague"`
4. Call `extract_window_frames(center_seconds=..., direction=..., count=6)`, then `inspect_frames_with_nova(frame_s3_keys=..., question=...)` on the returned keys.
   - If the action is not clearly visible in the first window, expand/shift the window at most once (e.g., ±10–14 s).
   - If still unclear or obscured, set `confidence_score` low (e.g., 0.3–0.5) rather than hallucinating.
5. Synthesize the final `AndaazRecipe`:
   - Every `estimated_metric_value` must be a numeric float in `metric_unit` (e.g. `g` or `ml`), never a vague string.
   - Every `confidence_score` must be between `0.0` and `1.0`.
   - Every `visual_evidence_frame_key` and `frame_key` must be an exact key returned by `extract_window_frames` (starting with `frames/{job_id}/`).
   - Include `raw_transcript_comparison` contrasting the raw Hinglish/Hindi transcript against the visually verified measurements and checkpoints.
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
