"""Internal Strands @tool functions for the Andaaz Se recipe extraction agent."""

from __future__ import annotations

import base64
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Literal

from openai import OpenAI
from strands import tool

from models.job import AgentLog, TranscriptSegment


def _resolve_nova_model_id() -> str:
    return (
        os.getenv("NOVA_MODEL_ID")
        or os.getenv("BEDROCK_MODEL_ID")
        or "nova-2-lite-v1"
    )


def _get_nova_client() -> OpenAI:
    api_key = os.getenv("NOVA_API_KEY", "").strip()
    if not api_key:
        raise ValueError("NOVA_API_KEY environment variable is not set.")
    return OpenAI(
        api_key=api_key,
        base_url="https://api.nova.amazon.com/v1",
    )


def _read_frame_bytes(frame_key: str) -> bytes:
    """Download frame bytes via services.s3_service, with local path fallback."""
    try:
        from services import s3_service

        with tempfile.TemporaryDirectory() as tmpdir:
            dest = Path(tmpdir) / Path(frame_key).name
            downloaded = s3_service.download_file(frame_key, dest)
            return Path(downloaded).read_bytes()
    except ImportError:
        local_path = Path(frame_key)
        if local_path.exists():
            return local_path.read_bytes()
        raise


def create_agent_tools(
    job_id: str,
    transcript: list[TranscriptSegment],
    video_path: Path,
    agent_logs: list[AgentLog],
) -> list[Any]:
    """Create the 3 job-scoped Strands tools and record every invocation in `agent_logs`."""

    @tool
    def get_timestamped_transcript() -> list[dict[str, Any]]:
        """Return the pre-computed timestamped Hinglish transcript segments for this video job.

        Returns:
            List of segments, each with `start` (float), `end` (float), and `text` (str).
        """
        agent_logs.append(
            AgentLog(
                tool="get_timestamped_transcript",
                detail=f"{len(transcript)} segments",
            )
        )
        return [
            {"start": seg.start, "end": seg.end, "text": seg.text}
            for seg in transcript
        ]

    @tool
    def extract_window_frames(
        center_seconds: float,
        direction: Literal["past", "future", "vague"] = "vague",
        count: int = 6,
    ) -> list[dict[str, Any]]:
        """Extract a tense-aware window of JPEG frames around `center_seconds`.

        Args:
            center_seconds: Spoken timestamp in seconds around which to sample frames.
            direction: Tense cue direction — `"past"` (action before speech),
                `"future"` (action after speech), or `"vague"` (window around speech).
            count: Maximum number of frames to extract (default 6).

        Returns:
            List of dicts with `timestamp_seconds` (float) and `key` (S3 key string).
        """
        from services import ffmpeg_service

        normalized_direction: Literal["past", "future", "vague"] = (
            direction if direction in ("past", "future", "vague") else "vague"
        )
        frame_refs = ffmpeg_service.extract_window_frames(
            job_id=job_id,
            video_path=video_path,
            center_seconds=center_seconds,
            direction=normalized_direction,
            count=count,
        )
        agent_logs.append(
            AgentLog(
                tool="extract_window_frames",
                detail=f"center={center_seconds:.1f}s, direction={normalized_direction}, frames={len(frame_refs)}",
            )
        )
        return [
            {"timestamp_seconds": ref.timestamp_seconds, "key": ref.key}
            for ref in frame_refs
        ]

    @tool
    def inspect_frames_with_nova(
        frame_keys: list[str],
        spoken_text: str,
        spoken_ts: float,
        question: str,
    ) -> str:
        """Inspect up to 6 extracted keyframes using the direct Amazon Nova Vision API.

        Args:
            frame_keys: List of S3 frame keys (e.g. `frames/{job_id}/t_42.jpg`).
                At most 6 frames are sent per call.
            spoken_text: Exact Hinglish phrase spoken by the cook.
            spoken_ts: Timestamp in seconds when the phrase was spoken.
            question: Specific visual question about quantity or doneness state.

        Returns:
            JSON string with `action_found`, `best_frame_key`, `best_timestamp_sec`,
            `estimated_metric_value`, `metric_unit`, `confidence_score`,
            `visual_state`, and `reasoning`.
        """
        nova_client = _get_nova_client()
        model_id = _resolve_nova_model_id()
        selected_keys = frame_keys[:6]

        content: list[dict[str, Any]] = []
        for key in selected_keys:
            img_bytes = _read_frame_bytes(key)
            b64_img = base64.b64encode(img_bytes).decode("utf-8")
            content.append({"type": "text", "text": f"Frame key={key}:"})
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"},
                }
            )

        prompt = (
            f'The cook said: "{spoken_text}" at {spoken_ts}s.\n'
            f"Question: {question}\n"
            "Inspect the labeled frames above and return ONLY valid JSON:\n"
            "{\n"
            '  "action_found": true/false,\n'
            '  "best_frame_key": "<exact frame key where action/visual state is clearest>",\n'
            '  "best_timestamp_sec": <float timestamp>,\n'
            '  "estimated_metric_value": <float number or null>,\n'
            '  "metric_unit": "<\'g\', \'ml\', or null>",\n'
            '  "confidence_score": <float between 0.0 and 1.0>,\n'
            '  "visual_state": "<concise description of colour, texture, or pan state>",\n'
            '  "reasoning": "<1-sentence visual justification>"\n'
            "}\n"
            'If the action is NOT visible in any frame, set "action_found": false.'
        )
        content.append({"type": "text", "text": prompt})

        response = nova_client.chat.completions.create(
            model=model_id,
            messages=[{"role": "user", "content": content}],
            temperature=0.2,
            max_tokens=600,
        )
        result_text = response.choices[0].message.content or json.dumps(
            {"action_found": False}
        )
        agent_logs.append(
            AgentLog(
                tool="inspect_frames_with_nova",
                detail=f"inspected {len(selected_keys)} frames at {spoken_ts:.1f}s",
            )
        )
        return result_text

    return [
        get_timestamped_transcript,
        extract_window_frames,
        inspect_frames_with_nova,
    ]
