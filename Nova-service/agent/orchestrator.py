import os
from typing import Callable

from dotenv import load_dotenv
from strands import Agent
from strands.hooks import BeforeToolCallEvent, HookProvider, HookRegistry
from strands_amazon_nova import NovaAPIModel

from agent.tools import (
    extract_window_frames,
    get_timestamped_transcript,
    inspect_frames_with_nova,
)
from models.recipe import AndaazRecipe

load_dotenv()

ORCHESTRATOR_SYSTEM_PROMPT = """You are Andaaz Se's culinary AI orchestrator. Your job is to convert a raw, unscripted Hinglish cooking video into a structured, beginner-friendly recipe (`AndaazRecipe`).

Follow these exact workflow rules:
1. Always call `get_timestamped_transcript(job_id)` first.
2. Scan the transcript for EVERY vague measurement ("thoda sa", "itna", "andaze se", "chutki bhar", "mutthi bhar", etc.) and EVERY visual doneness cue ("rang badal jaye", "sookh jaye", "ghee chhod de", "aisa dikhe", etc.). Also capture any explicit ingredients and cooking steps.
3. For each moment, classify speech tense (`"past"`, `"future"`, or `"both"`) and call `extract_window_frames(job_id, center_sec, direction)`.
   - Use `"past"` for completed actions (e.g., "daal diya", "ban gaya").
   - Use `"future"` for upcoming actions (e.g., "ab daalenge", "daalna hai").
   - Use `"both"` for ongoing/present or ambiguous cues (e.g., "thoda sa", "dekho aisa").
4. Call `inspect_frames_with_nova(frame_s3_keys, spoken_text, spoken_ts, question)` on the extracted frames.
5. If `action_found` is `false`, call `extract_window_frames(job_id, center_sec, direction, wide=True)` once and re-inspect with `inspect_frames_with_nova`. If still not found, set `confidence="low"` and use the closest extracted frame key.
6. Compute `sync_offset_sec = round(action_timestamp_sec - spoken_timestamp_sec, 1)` for every ingredient and every step (negative means the action happened before speech).
7. Synthesize the complete beginner-friendly `AndaazRecipe` using ONLY verified `s3_key` values returned by `extract_window_frames` for `evidence_frame_key` and `keyframe_s3_key`.

Edge-case handling:
- If the transcript has minimal speech or an obscured pour, do not fail. Use the closest available frames, set `confidence="low"`, explain what was visible in `visual_evidence`, and return a complete, valid `AndaazRecipe`.
- Never invent frame keys or timestamps that were not returned by the tools.
"""


class _ToolLogHook(HookProvider):
    """Forwards Strands tool-call events to an optional `on_log` callback."""

    def __init__(self, on_log: Callable[[str], None]) -> None:
        self._on_log = on_log

    def register_hooks(self, registry: HookRegistry, **kwargs) -> None:
        registry.add_callback(BeforeToolCallEvent, self._on_before_tool_call)

    def _on_before_tool_call(self, event: BeforeToolCallEvent) -> None:
        tool_name = event.tool_use.get("name", "unknown_tool")
        tool_input = event.tool_use.get("input", {})
        if isinstance(tool_input, dict):
            formatted_args = ", ".join(f"{k}={v!r}" for k, v in tool_input.items())
        else:
            formatted_args = repr(tool_input)
        self._on_log(f"Calling {tool_name}({formatted_args})")


def run_andaaz_agent(
    job_id: str,
    on_log: Callable[[str], None] | None = None,
) -> AndaazRecipe:
    """Run the Strands + Amazon Nova orchestrator to build an `AndaazRecipe`."""
    model = NovaAPIModel(
        api_key=os.getenv("NOVA_API_KEY"),
        model_id=os.getenv("NOVA_MODEL_ID", "nova-2-lite-v1"),
        params={"max_tokens": 3000, "temperature": 0.2},
    )

    hooks = [_ToolLogHook(on_log)] if on_log is not None else None

    agent = Agent(
        model=model,
        tools=[
            get_timestamped_transcript,
            extract_window_frames,
            inspect_frames_with_nova,
        ],
        system_prompt=ORCHESTRATOR_SYSTEM_PROMPT,
        hooks=hooks,
    )

    if on_log is not None:
        on_log(f"Starting Andaaz Se agent for job_id='{job_id}'")

    result = agent(
        f"Process cooking video job_id='{job_id}' and build the complete beginner recipe.",
        structured_output_model=AndaazRecipe,
    )
    return result.structured_output
