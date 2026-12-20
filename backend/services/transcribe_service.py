"""Amazon Transcribe multi-language (hi-IN + en-US) transcription service.

Writes raw Transcribe output to transcripts/{job_id}.json and keeps it as
evidence for the demo. See backend/docs/Integration-Contracts.md.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from config import get_settings
from models.job import TranscriptSegment

POLL_INTERVAL_SECONDS = 5
_JOB_NAME_UNSAFE = re.compile(r"[^0-9a-zA-Z._-]+")


class TranscribeJobFailed(Exception):
    """Raised when Amazon Transcribe fails or returns invalid output."""


class TranscribeTimeout(Exception):
    """Raised when a transcription job exceeds timeout_seconds."""


@dataclass
class TranscriptResult:
    segments: list[TranscriptSegment]
    raw_key: str
    language: str | None


def _transcribe_client():
    return boto3.client("transcribe", region_name=get_settings().aws_region)


def _s3_client():
    return boto3.client("s3", region_name=get_settings().aws_region)


def _build_job_name(job_id: str) -> str:
    safe_id = _JOB_NAME_UNSAFE.sub("-", job_id).strip("-") or "job"
    suffix = int(time.time())
    return f"andaaz-{safe_id}-{suffix}"[:200]


def _start_job(job_id: str, media_key: str, media_format: str, raw_key: str) -> str:
    settings = get_settings()
    bucket = settings.s3_bucket
    job_name = _build_job_name(job_id)

    try:
        _transcribe_client().start_transcription_job(
            TranscriptionJobName=job_name,
            Media={"MediaFileUri": f"s3://{bucket}/{media_key}"},
            MediaFormat=media_format.lower(),
            IdentifyMultipleLanguages=True,
            LanguageOptions=["hi-IN", "en-US"],
            OutputBucketName=bucket,
            OutputKey=raw_key,
        )
    except (ClientError, BotoCoreError) as exc:
        raise TranscribeJobFailed(f"Failed to start Transcribe job: {exc}") from exc

    return job_name


def _wait_for_job(job_name: str, timeout_seconds: int) -> None:
    client = _transcribe_client()
    deadline = time.monotonic() + timeout_seconds

    while True:
        try:
            response = client.get_transcription_job(TranscriptionJobName=job_name)
        except (ClientError, BotoCoreError) as exc:
            raise TranscribeJobFailed(f"Failed to poll Transcribe job {job_name}: {exc}") from exc

        job = response["TranscriptionJob"]
        status = job["TranscriptionJobStatus"]

        if status == "COMPLETED":
            return
        if status == "FAILED":
            reason = job.get("FailureReason", "Unknown Transcribe failure")
            raise TranscribeJobFailed(f"Transcribe job {job_name} failed: {reason}")

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TranscribeTimeout(
                f"Transcribe job {job_name} did not finish within {timeout_seconds}s"
            )
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def _fetch_raw_json(raw_key: str) -> dict:
    bucket = get_settings().s3_bucket
    try:
        response = _s3_client().get_object(Bucket=bucket, Key=raw_key)
        return json.loads(response["Body"].read().decode("utf-8"))
    except (ClientError, BotoCoreError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise TranscribeJobFailed(f"Failed to read transcript JSON at {raw_key}: {exc}") from exc


def _extract_language(raw_json: dict) -> str | None:
    results = raw_json.get("results", {})
    # IdentifyMultipleLanguages=True emits results.language_codes sorted by duration.
    language_codes = results.get("language_codes") or []
    if language_codes:
        top = max(language_codes, key=lambda entry: float(entry.get("duration_in_seconds", 0.0)))
        if top.get("language_code"):
            return str(top["language_code"])
    identified = results.get("language_identification") or []
    if identified:
        top = max(identified, key=lambda entry: float(entry.get("score", 0.0)))
        if top.get("code"):
            return str(top["code"])
    code = results.get("language_code")
    return str(code) if code else None


_SENTENCE_END_PUNCT = frozenset({".", "?", "!", "।"})
_SOFT_BREAK_PUNCT = frozenset({",", ";", ":"})
_MAX_SEGMENT_SECONDS = 8.0


def _parse_segments_from_items(items: list[dict]) -> list[TranscriptSegment]:
    """Build tight sentence-level segments from word timestamps.

    Amazon Transcribe's audio_segments can lump 30s of fast Shorts speech into
    one chunk; splitting on sentence punctuation (including Hindi danda '।')
    gives Udi's agent accurate cue timestamps.
    """
    segments: list[TranscriptSegment] = []
    words: list[str] = []
    start: float | None = None
    end: float | None = None

    def flush() -> None:
        nonlocal words, start, end
        if words and start is not None and end is not None:
            text = " ".join(words).strip()
            if text:
                segments.append(TranscriptSegment(start=start, end=end, text=text))
        words = []
        start = None
        end = None

    for item in items:
        item_type = item.get("type")
        alternatives = item.get("alternatives") or []
        content = alternatives[0].get("content", "") if alternatives else ""
        if not content:
            continue

        if item_type == "pronunciation":
            item_start = float(item["start_time"])
            item_end = float(item["end_time"])
            if start is not None and (item_end - start) > _MAX_SEGMENT_SECONDS and words:
                flush()
            if start is None:
                start = item_start
            end = item_end
            words.append(content)
        elif item_type == "punctuation" and words:
            words[-1] = f"{words[-1]}{content}"
            if content in _SENTENCE_END_PUNCT:
                flush()
            elif (
                content in _SOFT_BREAK_PUNCT
                and start is not None
                and end is not None
                and (end - start) >= (_MAX_SEGMENT_SECONDS / 2)
            ):
                flush()

    flush()
    return segments


def _parse_segments(raw_json: dict) -> list[TranscriptSegment]:
    results = raw_json.get("results", {})
    # Prefer word-level sentence splitting when items carry timestamps.
    items = results.get("items") or []
    if items:
        parsed_items = _parse_segments_from_items(items)
        if parsed_items:
            return parsed_items

    audio_segments = results.get("audio_segments") or []
    parsed: list[TranscriptSegment] = []
    for seg in audio_segments:
        text = str(seg.get("transcript", "")).strip()
        if not text:
            continue
        parsed.append(
            TranscriptSegment(
                start=float(seg["start_time"]),
                end=float(seg["end_time"]),
                text=text,
            )
        )
    return parsed


def transcribe(
    job_id: str,
    media_key: str,
    media_format: str = "mp4",
    timeout_seconds: int = 480,
) -> TranscriptResult:
    """Start, poll, store, and parse a Hinglish Transcribe job."""
    raw_key = f"transcripts/{job_id}.json"
    job_name = _start_job(job_id, media_key, media_format, raw_key)
    _wait_for_job(job_name, timeout_seconds)
    raw_json = _fetch_raw_json(raw_key)
    segments = _parse_segments(raw_json)
    language = _extract_language(raw_json)
    return TranscriptResult(segments=segments, raw_key=raw_key, language=language)
