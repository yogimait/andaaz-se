"""FFmpeg frame extraction and local temp video management.

Extracts lag-aligned JPEG keyframes (longest side <= 768 px, -q:v 4) and
uploads them to frames/{job_id}/t_{int(sec)}.jpg.
See backend/docs/Integration-Contracts.md.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from services import s3_service

Direction = Literal["past", "future", "vague"]

# Exact 2-second lag offsets from backend/docs/Pipeline.md
_DEFAULT_OFFSETS: dict[Direction, tuple[float, ...]] = {
    "past": (-8.0, -6.0, -4.0, -2.0, 0.0),
    "future": (0.0, 2.0, 4.0, 6.0, 8.0),
    "vague": (-4.0, -2.0, 0.0, 2.0, 4.0, 6.0),
}

_DIRECTION_BOUNDS: dict[Direction, tuple[float, float]] = {
    "past": (-8.0, 0.0),
    "future": (0.0, 8.0),
    "vague": (-4.0, 6.0),
}

_SUPPORTED_SUFFIXES = (".mp4", ".mov")


class FFmpegFailed(Exception):
    """Raised when source download, ffprobe, or ffmpeg extraction fails."""


@dataclass
class FrameRef:
    timestamp_seconds: float
    key: str


def _resolve_source_key(job_id: str) -> tuple[str, str]:
    for suffix in _SUPPORTED_SUFFIXES:
        key = f"raw/{job_id}{suffix}"
        if s3_service.object_exists(key):
            return key, suffix
    raise FFmpegFailed(f"Source video not found in S3 for job {job_id}")


def download_source(job_id: str, local_dir: Path = Path("/tmp")) -> Path:
    """Download raw/{job_id}.mp4|mov once to local_dir and return the local Path."""
    try:
        key, suffix = _resolve_source_key(job_id)
        target = Path(local_dir) / f"{job_id}{suffix}"
        return s3_service.download_file(key, target)
    except FFmpegFailed:
        raise
    except Exception as exc:  # noqa: BLE001 - mapped to FFmpegFailed per contract
        raise FFmpegFailed(f"Failed to download source video for {job_id}: {exc}") from exc


def _probe_duration(video_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30)
        duration = float(proc.stdout.strip())
    except (subprocess.SubprocessError, ValueError, OSError) as exc:
        raise FFmpegFailed(f"ffprobe failed for {video_path}: {exc}") from exc

    if duration <= 0:
        raise FFmpegFailed(f"Invalid video duration ({duration}) for {video_path}")
    return duration


def _compute_timestamps(
    center_seconds: float,
    duration_seconds: float,
    direction: Direction,
    count: int,
) -> list[int]:
    if direction not in _DEFAULT_OFFSETS:
        raise FFmpegFailed(f"Unsupported direction: {direction}")

    if count <= 0:
        return []

    if count == 6:
        offsets = _DEFAULT_OFFSETS[direction]
    else:
        low, high = _DIRECTION_BOUNDS[direction]
        if count == 1:
            offsets = (0.0,)
        else:
            step = (high - low) / (count - 1)
            offsets = tuple(low + i * step for i in range(count))

    max_ts = max(0.0, duration_seconds - 0.1)
    seen: set[int] = set()
    timestamps: list[int] = []
    for offset in offsets:
        clamped = min(max(center_seconds + offset, 0.0), max_ts)
        sec = int(clamped)
        if sec not in seen:
            seen.add(sec)
            timestamps.append(sec)
    return timestamps


def _extract_single_frame(video_path: Path, timestamp_sec: int, output_path: Path) -> None:
    cmd = [
        "ffmpeg",
        "-ss",
        str(timestamp_sec),
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        "scale='min(768,iw)':'min(768,ih)':force_original_aspect_ratio=decrease",
        "-q:v",
        "4",
        "-y",
        str(output_path),
    ]
    try:
        subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=60)
    except (subprocess.SubprocessError, OSError) as exc:
        raise FFmpegFailed(f"ffmpeg failed at t={timestamp_sec}s for {video_path}: {exc}") from exc

    if not output_path.exists() or output_path.stat().st_size == 0:
        raise FFmpegFailed(f"ffmpeg produced no frame at t={timestamp_sec}s for {video_path}")


def extract_window_frames(
    job_id: str,
    video_path: Path,
    center_seconds: float,
    direction: Direction,
    count: int = 6,
) -> list[FrameRef]:
    """Slice lag-aligned keyframes around center_seconds and upload them to S3."""
    source = Path(video_path)
    if not source.exists():
        raise FFmpegFailed(f"Local video file does not exist: {source}")

    duration = _probe_duration(source)
    timestamps = _compute_timestamps(center_seconds, duration, direction, count)

    scratch_dir = source.parent / f"andaaz_frames_{job_id}"
    scratch_dir.mkdir(parents=True, exist_ok=True)

    refs: list[FrameRef] = []
    try:
        for sec in timestamps:
            local_frame = scratch_dir / f"t_{sec}.jpg"
            key = f"frames/{job_id}/t_{sec}.jpg"
            try:
                _extract_single_frame(source, sec, local_frame)
                s3_service.upload_file(local_frame, key, content_type="image/jpeg")
                refs.append(FrameRef(timestamp_seconds=float(sec), key=key))
            finally:
                if local_frame.exists():
                    local_frame.unlink(missing_ok=True)
    except FFmpegFailed:
        raise
    except Exception as exc:  # noqa: BLE001 - mapped to FFmpegFailed per contract
        raise FFmpegFailed(f"Frame extraction/upload failed for {job_id}: {exc}") from exc
    finally:
        shutil.rmtree(scratch_dir, ignore_errors=True)

    return refs


def cleanup(job_id: str, local_dir: Path = Path("/tmp")) -> None:
    """Remove downloaded source video and any frame scratch directory for job_id."""
    base = Path(local_dir)
    for suffix in _SUPPORTED_SUFFIXES:
        path = base / f"{job_id}{suffix}"
        if path.exists():
            path.unlink(missing_ok=True)
    shutil.rmtree(base / f"andaaz_frames_{job_id}", ignore_errors=True)
