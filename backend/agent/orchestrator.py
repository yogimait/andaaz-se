"""Strands Agent orchestrator for Andaaz Se using the direct Amazon Nova API."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Coroutine, TypeVar

from openai import OpenAI
from pydantic import ValidationError
from strands import Agent
from strands_amazon_nova import NovaAPIModel

from agent.tools import _resolve_nova_api_key, _resolve_nova_model_id, create_agent_tools
from models.job import AgentLog, TranscriptSegment
from models.recipe import AndaazRecipe

_T = TypeVar("_T")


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
2. List **every distinct ingredient** mentioned across ALL transcript segments.
   - CRITICAL: A single transcript segment often mentions 2–5 ingredients (e.g., "पानी में नमक डाल के पास्ता पका लेंगे" has Water, Salt, AND Pasta; "तेल, टमाटर, लहसुन, नमक" has 4 ingredients). You MUST keep EVERY ingredient as its own separate entry—never drop secondary ingredients or only keep 1 ingredient per segment, and never merge two ingredients into one entry.
   - Also identify the key visual doneness checkpoints.
3. For each segment with ingredients or checkpoints, use the segment's exact `start` timestamp as `center_seconds`, and classify speech-to-action lag direction:
   - Past tense ("daal diya", "डाल दिया", "ban gaya") -> `direction="past"`
   - Future tense ("ab daalenge", "अब डालेंगे") -> `direction="future"`
   - Present / vague ("thoda sa", "dekho aisa", "थोड़ा सा") -> `direction="vague"`
4. Call `extract_window_frames(center_seconds=..., direction=..., count=6)` once per unique segment timestamp, then call `inspect_frames_with_nova(frame_s3_keys=..., question=...)` asking it to visually estimate **every ingredient mentioned in that segment** plus any doneness cue.
   - If an action is not clearly visible in the first window, expand/shift the window at most once (e.g., ±10–14 s).
   - If an ingredient's pour/pinch is fast or partially obscured, still include that ingredient with a realistic culinary estimate in `g` or `ml` from the visible pan/portion size and set `confidence_score` low (0.35–0.55). NEVER drop an ingredient and NEVER output `0` or `null` for `estimated_metric_value`.
5. In your final response, output a **concise, deterministic** summary (no fluff) containing:
   - `recipe_title`, `cuisine_region`, `servings`, `prep_time_minutes`, `cook_time_minutes`
   - ALL distinct verified `ingredients` in chronological order (every single ingredient from every segment, with strictly positive numeric `estimated_metric_value > 0` in `g` or `ml`, `confidence_score`, `source_timestamp_seconds`, and exact `visual_evidence_frame_key`)
   - **4–8 distinct chronological `steps`** (NEVER collapse the entire recipe into 1 step! Split into clear cooking stages—e.g. tempering/aromatics, tomato/spice base, main cook/simmer, finishing/tempering/plating—each with its own `start_timestamp`, `end_timestamp`, and 1–2 `checkpoints` with exact `frame_key`)
   - `raw_transcript_comparison` entries for the key cues.
"""


def _run_coro(coro: Coroutine[object, object, _T]) -> _T:
    """Run an async coroutine safely from either sync code or an active event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


async def _extract_structured_recipe(
    model: NovaAPIModel,
    prompt_text: str,
) -> AndaazRecipe | None:
    messages = [{"role": "user", "content": [{"text": prompt_text}]}]
    system_prompt = (
        "Convert the verified cooking video analysis into a valid AndaazRecipe. "
        "Use ONLY verified frame keys and timestamps from the analysis. "
        "Include EVERY distinct ingredient mentioned in the analysis and transcript (never drop secondary ingredients from multi-ingredient segments). "
        "Every ingredient MUST have a positive numeric estimated_metric_value (> 0) in 'g' or 'ml'—never 0 or null. "
        "Split the recipe into 4–8 distinct chronological steps (NEVER put the whole recipe into 1 step), each with its own time window and 1–2 visual checkpoints."
    )
    try:
        async for event in model.structured_output(
            AndaazRecipe,
            messages,  # type: ignore[arg-type]
            system_prompt=system_prompt,
        ):
            if "output" in event:
                output = event["output"]
                return (
                    output
                    if isinstance(output, AndaazRecipe)
                    else AndaazRecipe.model_validate(output)
                )
    except ValidationError:
        raise
    except Exception:
        # Fallback to direct Nova JSON-object completion if tool-forced structured_output
        # hits model_generation_failed on large recipes.
        client = OpenAI(
            api_key=_resolve_nova_api_key(),
            base_url="https://api.nova.amazon.com/v1",
        )
        schema_json = json.dumps(AndaazRecipe.model_json_schema(), ensure_ascii=False)
        resp = client.chat.completions.create(
            model=_resolve_nova_model_id(),
            messages=[
                {
                    "role": "system",
                    "content": (
                        f"{system_prompt}\n"
                        "Return ONLY valid JSON matching this JSON Schema (no markdown fences, no commentary):\n"
                        f"{schema_json}"
                    ),
                },
                {"role": "user", "content": prompt_text},
            ],
            temperature=0.0,
            max_tokens=8192,
        )
        raw_content = (resp.choices[0].message.content or "").strip()
        if raw_content.startswith("```"):
            raw_content = raw_content.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        return AndaazRecipe.model_validate_json(raw_content)
    return None


def _snap_frame_keys_to_extracted(
    recipe: AndaazRecipe,
    extracted_frames: dict[float, str],
) -> AndaazRecipe:
    """Ensure every frame key in `recipe` exists in `extracted_frames`, snapping to nearest if needed."""
    if not extracted_frames:
        return recipe

    valid_keys = set(extracted_frames.values())

    def _nearest_key(target_sec: float, current_key: str) -> str:
        if current_key in valid_keys:
            return current_key
        nearest_ts = min(extracted_frames.keys(), key=lambda ts: abs(ts - target_sec))
        return extracted_frames[nearest_ts]

    for ing in recipe.ingredients:
        ing.visual_evidence_frame_key = _nearest_key(
            ing.source_timestamp_seconds, ing.visual_evidence_frame_key
        )
    for step in recipe.steps:
        for cp in step.checkpoints:
            cp.frame_key = _nearest_key(cp.timestamp_seconds, cp.frame_key)
    return recipe


def run_recipe_extraction(
    job_id: str,
    transcript: list[TranscriptSegment],
    video_path: Path,
) -> RecipeResult:
    """Run the Strands + Amazon Nova orchestrator and return a validated `RecipeResult`."""
    agent_logs: list[AgentLog] = []
    extracted_frames: dict[float, str] = {}
    tools = create_agent_tools(
        job_id=job_id,
        transcript=transcript,
        video_path=video_path,
        agent_logs=agent_logs,
        extracted_frames=extracted_frames,
    )

    try:
        model = NovaAPIModel(
            api_key=os.getenv("NOVA_API_KEY"),
            model_id=_resolve_nova_model_id(),
            params={"max_tokens": 8192, "temperature": 0.0},
        )
        agent = Agent(
            model=model,
            tools=tools,
            system_prompt=ORCHESTRATOR_SYSTEM_PROMPT,
        )
    except Exception as exc:  # noqa: BLE001
        raise AgentModelFailed(f"Failed to initialize NovaAPIModel agent: {exc}") from exc

    prompt = (
        f"Process cooking video job_id='{job_id}' using the available tools and gather all "
        "verified ingredients, metric estimates, steps, visual checkpoints, and transcript comparisons."
    )

    try:
        agent_response = agent(prompt)
    except Exception as exc:  # noqa: BLE001
        raise AgentModelFailed(f"Amazon Nova model call failed: {exc}") from exc

    analysis_text = str(agent_response)
    transcript_json = json.dumps(
        [{"start": s.start, "end": s.end, "text": s.text} for s in transcript],
        ensure_ascii=False,
    )
    synthesis_prompt = (
        f"Job ID: {job_id}\n\n"
        f"Raw Transcript:\n{transcript_json}\n\n"
        f"Verified Visual & Culinary Analysis:\n{analysis_text}"
    )

    last_validation_error: Exception | None = None
    for attempt in range(2):
        try:
            call_prompt = (
                synthesis_prompt
                if attempt == 0
                else f"{synthesis_prompt}\n\nEnsure every field strictly conforms to the AndaazRecipe schema."
            )
            validated = _run_coro(_extract_structured_recipe(model, call_prompt))
        except ValidationError as exc:
            last_validation_error = exc
            continue
        except Exception as exc:  # noqa: BLE001
            raise AgentModelFailed(f"Amazon Nova structured output failed: {exc}") from exc

        if validated is None:
            last_validation_error = ValueError("Model returned empty structured output.")
            continue

        validated = _snap_frame_keys_to_extracted(validated, extracted_frames)
        return RecipeResult(
            recipe=validated.model_dump(),
            agent_logs=agent_logs,
        )

    raise AgentOutputInvalid(
        f"Structured output failed AndaazRecipe validation after retries: {last_validation_error}"
    )
