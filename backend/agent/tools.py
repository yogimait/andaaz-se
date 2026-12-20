"""Internal Strands @tool functions for the Andaaz Se recipe extraction agent."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Literal

from openai import OpenAI
from strands import tool

from models.job import AgentLog, TranscriptSegment


def _resolve_nova_api_key() -> str:
    api_key = os.getenv("NOVA_API_KEY", "").strip()
    if not api_key:
        raise ValueError("NOVA_API_KEY environment variable is not set.")
    return api_key


def _resolve_nova_model_id() -> str:
    nova_model = os.getenv("NOVA_MODEL_ID", "").strip()
    if nova_model:
        return nova_model
    bedrock_model = os.getenv("BEDROCK_MODEL_ID", "").strip()
    if bedrock_model and not (
        bedrock_model.startswith("arn:")
        or bedrock_model.startswith("us.")
        or bedrock_model.startswith("amazon.")
    ):
        return bedrock_model
    return "nova-pro-v1"


def _get_nova_client() -> OpenAI:
    return OpenAI(
        api_key=_resolve_nova_api_key(),
        base_url="https://api.nova.amazon.com/v1",
    )


def _read_frame_bytes(frame_key: str) -> bytes:
    """Download frame bytes via services.s3_service.download_file inside a temp dir."""
    from services import s3_service

    with tempfile.TemporaryDirectory() as tmpdir:
        dest = Path(tmpdir) / Path(frame_key).name
        downloaded = s3_service.download_file(frame_key, dest)
        return Path(downloaded).read_bytes()


def create_agent_tools(
    job_id: str,
    transcript: list[TranscriptSegment],
    video_path: Path,
    agent_logs: list[AgentLog],
    extracted_frames: dict[float, str] | None = None,
) -> list[Any]:
    """Create the 3 job-scoped Strands tools and record every invocation in `agent_logs`."""
    extract_lock = threading.Lock()

    @tool
    def get_timestamped_transcript() -> list[dict[str, Any]]:
        """Return the pre-computed timestamped transcript segments for this video job.

        Preserves original Devanagari Hindi, Romanized Hinglish, and English phrasing.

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
            direction: Speech-to-action lag direction — strictly `"past"` ([-8, 0]),
                `"future"` ([0, +8]), or `"vague"` ([-4, +6]).
            count: Maximum number of frames to extract (default 6).

        Returns:
            List of FrameRef dicts with `timestamp_seconds` (float) and `key` (`frames/{job_id}/t_{sec}.jpg`).
        """
        from services import ffmpeg_service

        normalized_direction: Literal["past", "future", "vague"] = (
            direction if direction in ("past", "future", "vague") else "vague"
        )
        with extract_lock:
            frame_refs = ffmpeg_service.extract_window_frames(
                job_id=job_id,
                video_path=video_path,
                center_seconds=center_seconds,
                direction=normalized_direction,
                count=count,
            )
        if extracted_frames is not None:
            for ref in frame_refs:
                extracted_frames[float(ref.timestamp_seconds)] = ref.key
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
        frame_s3_keys: list[str],
        question: str,
    ) -> str:
        """Inspect up to 6 extracted keyframes using the direct Amazon Nova Vision API.

        Args:
            frame_s3_keys: List of S3 frame keys (e.g. `frames/{job_id}/t_42.jpg`).
                At most 6 frames are sent per call.
            question: Specific visual question including spoken cue context, asking for
                peak-action timestamp, estimated metric quantity, and visual doneness cues.

        Returns:
            JSON string describing peak action frame/timestamp, estimated metric quantity,
            observable visual doneness cues, visibility, and confidence score.
        """
        nova_client = _get_nova_client()
        model_id = _resolve_nova_model_id()
        selected_keys = frame_s3_keys[:6]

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
            f"Question: {question}\n"
            "Inspect the labeled frames above and identify:\n"
            "(a) the exact peak-action frame key & timestamp,\n"
            '(b) concrete estimated metric quantity in grams ("g") or milliliters ("ml") by visually judging the pan, pot, bowl, spoon, ladle, or portion size—even when the cook did NOT state a measurement in speech (e.g., for vague cues like "thoda sa", "itna", "andaze se", "चुटकी भर", "थोड़ा सा", or unmeasured pours). NEVER return 0 or null when the ingredient or dish is visible; give your best visual culinary estimate and lower confidence_score (0.35–0.6) if partially obscured,\n'
            "(c) observable visual doneness cues (color, texture, oil separation, thickness), and\n"
            "(d) whether the action was clearly visible or obscured.\n\n"
            "Return ONLY valid JSON:\n"
            "{\n"
            '  "action_found": true/false,\n'
            '  "visible_clarity": "clear" | "obscured",\n'
            '  "best_frame_key": "<exact frame key where action/visual state is clearest>",\n'
            '  "best_timestamp_sec": <float timestamp>,\n'
            '  "estimated_metric_value": <positive float > 0>,\n'
            '  "metric_unit": "g" | "ml",\n'
            '  "confidence_score": <float between 0.0 and 1.0>,\n'
            '  "visual_state": "<concise description of colour, texture, oil separation, or thickness>",\n'
            '  "reasoning": "<1-sentence visual justification>"\n'
            "}\n"
            'If the action is NOT visible in any frame, set "action_found": false and "visible_clarity": "obscured", but still provide a reasonable positive visual estimate from the pan/portion if the ingredient is part of the dish.'
        )
        content.append({"type": "text", "text": prompt})

        response = nova_client.chat.completions.create(
            model=model_id,
            messages=[{"role": "user", "content": content}],
            temperature=0.0,
            max_tokens=1024,
        )
        result_text = response.choices[0].message.content or json.dumps(
            {"action_found": False, "visible_clarity": "obscured"}
        )
        agent_logs.append(
            AgentLog(
                tool="inspect_frames_with_nova",
                detail=f"inspected {len(selected_keys)} frames: {question[:80]}",
            )
        )
        return result_text

    return [
        get_timestamped_transcript,
        extract_window_frames,
        inspect_frames_with_nova,
    ]
