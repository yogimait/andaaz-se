import base64
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import boto3
from dotenv import load_dotenv
from openai import OpenAI
from strands import tool

load_dotenv()


def _get_storage_mode() -> str:
    return os.getenv("STORAGE_MODE", "s3").strip().lower()


def _get_local_data_dir() -> Path:
    return Path(os.getenv("LOCAL_DATA_DIR", "./tmp"))


def _get_s3_bucket() -> str:
    bucket = os.getenv("S3_BUCKET", "").strip()
    if not bucket:
        raise ValueError("S3_BUCKET environment variable is not set.")
    return bucket


def _get_s3_client():
    return boto3.client("s3", region_name=os.getenv("AWS_REGION", "us-east-1"))


def _get_nova_client() -> OpenAI:
    api_key = os.getenv("NOVA_API_KEY", "").strip()
    if not api_key:
        raise ValueError("NOVA_API_KEY environment variable is not set.")
    return OpenAI(
        api_key=api_key,
        base_url="https://api.nova.amazon.com/v1",
    )


def _read_json_from_storage(key: str) -> dict[str, Any]:
    if _get_storage_mode() == "local":
        path = _get_local_data_dir() / key
        if not path.exists():
            raise FileNotFoundError(f"Local file not found: {path}")
        return json.loads(path.read_text(encoding="utf-8"))

    s3 = _get_s3_client()
    obj = s3.get_object(Bucket=_get_s3_bucket(), Key=key)
    return json.loads(obj["Body"].read().decode("utf-8"))


def _read_bytes_from_storage(key: str) -> bytes:
    if _get_storage_mode() == "local":
        path = _get_local_data_dir() / key
        if not path.exists():
            direct = Path(key)
            if direct.exists():
                return direct.read_bytes()
            raise FileNotFoundError(f"Local frame file not found: {path}")
        return path.read_bytes()

    s3 = _get_s3_client()
    obj = s3.get_object(Bucket=_get_s3_bucket(), Key=key)
    return obj["Body"].read()


def _ensure_local_video(job_id: str) -> Path:
    if _get_storage_mode() == "local":
        local_video = _get_local_data_dir() / "raw" / f"{job_id}.mp4"
        if not local_video.exists():
            raise FileNotFoundError(f"Local video not found: {local_video}")
        return local_video

    cached_video = Path(tempfile.gettempdir()) / f"{job_id}.mp4"
    if cached_video.exists() and cached_video.stat().st_size > 0:
        return cached_video

    s3 = _get_s3_client()
    s3.download_file(_get_s3_bucket(), f"raw/{job_id}.mp4", str(cached_video))
    return cached_video


def _get_video_duration(video_path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(result.stdout.strip())


def _group_transcribe_items(items: list[dict[str, Any]], chunk_seconds: float = 6.0) -> list[dict[str, Any]]:
    """Group Amazon Transcribe word/punctuation items into ~5-8s segments."""
    segments: list[dict[str, Any]] = []
    chunk_start: float | None = None
    chunk_end: float | None = None
    tokens: list[str] = []

    for item in items:
        alts = item.get("alternatives") or []
        content = alts[0].get("content", "") if alts else ""
        if not content:
            continue

        item_type = item.get("type", "pronunciation")
        start_raw = item.get("start_time")
        end_raw = item.get("end_time")

        if item_type == "punctuation" or start_raw is None or end_raw is None:
            if tokens:
                tokens[-1] = f"{tokens[-1]}{content}"
            elif segments:
                segments[-1]["text"] = f"{segments[-1]['text']}{content}"
            continue

        start_t = float(start_raw)
        end_t = float(end_raw)

        if chunk_start is None:
            chunk_start = start_t
        chunk_end = end_t
        tokens.append(content)

        if chunk_end - chunk_start >= chunk_seconds:
            segments.append(
                {
                    "start": round(chunk_start, 2),
                    "end": round(chunk_end, 2),
                    "text": " ".join(tokens).strip(),
                }
            )
            chunk_start = None
            chunk_end = None
            tokens = []

    if tokens and chunk_start is not None and chunk_end is not None:
        segments.append(
            {
                "start": round(chunk_start, 2),
                "end": round(chunk_end, 2),
                "text": " ".join(tokens).strip(),
            }
        )

    return segments


@tool
def get_timestamped_transcript(job_id: str) -> list[dict]:
    """Load and parse the Amazon Transcribe JSON transcript for a cooking video job.

    Reads from `s3://{S3_BUCKET}/transcripts/{job_id}.json` in S3 mode or
    `{LOCAL_DATA_DIR}/transcripts/{job_id}.json` in local mode. Prefers
    `results.audio_segments` and falls back to grouping `results.items` into
    ~6-second chunks.

    Args:
        job_id: Unique identifier of the cooking video job.

    Returns:
        A list of transcript segments, each with `start` (float seconds),
        `end` (float seconds), and `text` (str).
    """
    data = _read_json_from_storage(f"transcripts/{job_id}.json")
    results = data.get("results", {})

    audio_segments = results.get("audio_segments")
    if audio_segments:
        parsed: list[dict] = []
        for seg in audio_segments:
            text = (seg.get("transcript") or "").strip()
            if not text:
                continue
            parsed.append(
                {
                    "start": round(float(seg["start_time"]), 2),
                    "end": round(float(seg["end_time"]), 2),
                    "text": text,
                }
            )
        if parsed:
            return parsed

    items = results.get("items", [])
    return _group_transcribe_items(items)


@tool
def extract_window_frames(
    job_id: str,
    center_sec: float,
    direction: str = "both",
    wide: bool = False,
) -> list[dict]:
    """Extract a tense-aware window of JPEG frames around a spoken timestamp.

    Samples frames before, around, or after `center_sec` to align audio-visual lag,
    scales them to at most 768px wide, and stores them in S3 or local storage.

    Args:
        job_id: Unique identifier of the cooking video job.
        center_sec: Spoken timestamp in seconds around which to sample frames.
        direction: Speech tense direction: `"past"` ([-8, -6, -4, -2, 0]),
            `"future"` ([0, 2, 4, 6, 8]), or `"both"` ([-4, -2, 0, 2, 4, 6]).
        wide: If True, uses a wider fallback window ([-14, -10, -6, 6, 10, 14]).

    Returns:
        A list of dicts containing `timestamp_sec` (float) and `s3_key` (str)
        for each extracted JPEG frame.
    """
    if wide:
        offsets = [-14, -10, -6, 6, 10, 14]
    elif direction == "past":
        offsets = [-8, -6, -4, -2, 0]
    elif direction == "future":
        offsets = [0, 2, 4, 6, 8]
    else:
        offsets = [-4, -2, 0, 2, 4, 6]

    video_path = _ensure_local_video(job_id)
    duration = _get_video_duration(video_path)
    max_ts = max(0.0, duration - 0.5)

    # Clamp and deduplicate target timestamps while preserving order.
    seen_ts: set[float] = set()
    target_timestamps: list[float] = []
    for offset in offsets:
        clamped = round(min(max(0.0, center_sec + offset), max_ts), 1)
        if clamped not in seen_ts:
            seen_ts.add(clamped)
            target_timestamps.append(clamped)

    storage_mode = _get_storage_mode()
    local_frames_dir = _get_local_data_dir() / "frames" / job_id
    if storage_mode == "local":
        local_frames_dir.mkdir(parents=True, exist_ok=True)
    else:
        s3 = _get_s3_client()
        bucket = _get_s3_bucket()

    extracted: list[dict] = []
    for ts in target_timestamps:
        filename = f"t_{ts:.1f}.jpg"
        s3_key = f"frames/{job_id}/{filename}"

        if storage_mode == "local":
            out_path = local_frames_dir / filename
        else:
            temp_dir = Path(tempfile.gettempdir()) / "andaaz_frames" / job_id
            temp_dir.mkdir(parents=True, exist_ok=True)
            out_path = temp_dir / filename

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                f"{ts:.1f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-vf",
                "scale='min(768,iw)':-2",
                "-q:v",
                "4",
                str(out_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )

        if storage_mode != "local":
            s3.upload_file(
                str(out_path),
                bucket,
                s3_key,
                ExtraArgs={"ContentType": "image/jpeg"},
            )

        extracted.append({"timestamp_sec": ts, "s3_key": s3_key})

    return extracted


@tool
def inspect_frames_with_nova(
    frame_s3_keys: list[str],
    spoken_text: str,
    spoken_ts: float,
    question: str,
) -> str:
    """Inspect up to 6 video keyframes using the Amazon Nova Vision API.

    Args:
        frame_s3_keys: List of frame S3 keys (or local-relative keys) to inspect.
            At most 6 frames are sent per call.
        spoken_text: Exact Hinglish/Hindi phrase spoken by the cook.
        spoken_ts: Timestamp in seconds when the phrase was spoken.
        question: Specific visual question to answer about ingredient quantity
            or visual doneness state.

    Returns:
        Compact JSON string from Amazon Nova Vision describing whether the
        action was found, the best frame key, timestamp, quantity estimate,
        confidence, visual state, and reasoning.
    """
    nova_client = _get_nova_client()
    model_id = os.getenv("NOVA_MODEL_ID", "nova-2-lite-v1")

    content: list[dict[str, Any]] = []
    for key in frame_s3_keys[:6]:
        img_bytes = _read_bytes_from_storage(key)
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
        '  "estimated_quantity": "<concrete measurement like \'~2 tbsp\' or null>",\n'
        '  "confidence": "high" | "medium" | "low",\n'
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
    return response.choices[0].message.content or "{}"
