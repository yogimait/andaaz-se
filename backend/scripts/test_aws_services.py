r"""Standalone end-to-end test for Gauru's three AWS/video services.

Runs against real AWS (S3, Amazon Transcribe, FFmpeg) without touching pytest.
From backend/:

    .\.venv\Scripts\Activate.ps1
    python scripts/test_aws_services.py

Optional flags:
    --video <path>       Override the input .mp4/.mov path
    --local-dir <path>   Temp folder for downloaded video & frame probe
    --anchor <seconds>   Override cue anchor timestamp for frame extraction
    --timeout <seconds>  Transcribe poll timeout (default: 480)
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv

# Ensure backend/.env is loaded even if invoked from repo root.
load_dotenv(BACKEND_DIR / ".env", override=False)

import httpx

from config import get_settings
from services import ffmpeg_service, s3_service, transcribe_service

DEFAULT_VIDEO = (
    BACKEND_DIR
    / "videos"
    / "Paneer Bhurji Shorts YouTubeShorts PaneerRecipe PaneerBhurji.mp4"
)

_CUE_WORDS = (
    "namak",
    "salt",
    "mirch",
    "haldi",
    "paneer",
    "tel",
    "oil",
    "ghee",
    "pyaz",
    "onion",
    "tamatar",
    "tomato",
    "masala",
    "thoda",
    "chamach",
    "daal",
    "नमक",
    "मिर्च",
    "हल्दी",
    "पनीर",
    "तेल",
    "घी",
    "प्याज",
    "टमाटर",
    "मसाला",
    "थोड़ा",
    "चम्मच",
)

_CONTENT_TYPES = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
}


def _configure_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _probe_media(path: Path) -> tuple[int, int, float | None]:
    """Return (width, height, duration_seconds_or_none) using ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30)
    data = json.loads(proc.stdout)
    streams = data.get("streams") or []
    if not streams:
        raise AssertionError(f"ffprobe found no video stream in {path}")
    width = int(streams[0]["width"])
    height = int(streams[0]["height"])
    raw_duration = (data.get("format") or {}).get("duration")
    duration = float(raw_duration) if raw_duration is not None else None
    return width, height, duration


def _pick_anchor_timestamp(segments, duration: float) -> tuple[float, str]:
    for seg in segments:
        lower = seg.text.lower()
        for word in _CUE_WORDS:
            if word in lower:
                midpoint = (seg.start + seg.end) / 2.0
                return min(max(midpoint, 0.0), max(0.0, duration - 1.0)), f"cue '{word}': {seg.text}"
    fallback = min(25.0, max(0.0, duration / 2.0))
    return fallback, "fallback midpoint (no cue keyword matched)"


def _step(num: int, title: str) -> None:
    print(f"\n=== Step {num}: {title} ===")


def main() -> int:
    _configure_stdout()

    parser = argparse.ArgumentParser(description="E2E AWS test for Andaaz Se backend services.")
    parser.add_argument("--video", type=Path, default=DEFAULT_VIDEO)
    parser.add_argument(
        "--local-dir",
        type=Path,
        default=Path(tempfile.gettempdir()) / "andaaz_e2e",
    )
    parser.add_argument("--anchor", type=float, default=None)
    parser.add_argument("--timeout", type=int, default=480)
    args = parser.parse_args()

    settings = get_settings()
    video_file = args.video.resolve()
    local_dir = args.local_dir.resolve()
    job_id = f"e2e-paneer-{uuid.uuid4().hex[:8]}"
    suffix = video_file.suffix.lower()
    if suffix not in _CONTENT_TYPES:
        raise AssertionError(f"Unsupported video extension {suffix!r}; expected .mp4 or .mov")
    content_type = _CONTENT_TYPES[suffix]
    media_format = suffix.lstrip(".")
    raw_key = f"raw/{job_id}{suffix}"
    expected_frame_re = re.compile(rf"^frames/{re.escape(job_id)}/t_\d+\.jpg$")

    # Step 1: Pre-flight checks
    _step(1, "Pre-flight checks")
    if not video_file.exists():
        raise AssertionError(f"Video file not found: {video_file}")
    size_bytes = video_file.stat().st_size
    width, height, duration = _probe_media(video_file)
    assert duration is not None and duration > 0, f"Invalid video duration: {duration}"
    print(f"Job ID      : {job_id}")
    print(f"AWS Region  : {settings.aws_region}")
    print(f"S3 Bucket   : {settings.s3_bucket}")
    print(f"Video File  : {video_file.name}")
    print(f"Size        : {size_bytes:,} bytes ({size_bytes / (1024 * 1024):.2f} MB)")
    print(f"Resolution  : {width}x{height} | Duration: {duration:.2f}s")
    print(f"Local Temp  : {local_dir}")

    # Step 2: Negative HeadObject check (proves s3:ListBucket via s3_service)
    _step(2, "Negative object_exists check (missing key)")
    assert s3_service.object_exists(raw_key) is False, f"Expected missing key to return False: {raw_key}"
    print(f"PASS: object_exists('{raw_key}') == False")

    # Step 3: Presigned PUT + real HTTP PUT upload (simulates browser)
    _step(3, "Presigned PUT upload to S3")
    t0 = time.monotonic()
    put_url = s3_service.presign_put(raw_key, content_type, expires_in=900)
    with httpx.Client(timeout=120.0) as client:
        with video_file.open("rb") as fh:
            resp = client.put(
                put_url,
                content=fh,
                headers={"Content-Type": content_type},
            )
    assert resp.status_code == 200, f"Presigned PUT failed with HTTP {resp.status_code}: {resp.text[:300]}"
    etag = resp.headers.get("ETag")
    assert etag, "Presigned PUT response missing ETag header"
    print(f"PASS: Uploaded {raw_key} in {time.monotonic() - t0:.2f}s (HTTP 200, ETag={etag})")

    # Step 4: Positive HeadObject check
    _step(4, "Positive object_exists check (uploaded video)")
    assert s3_service.object_exists(raw_key) is True, f"Expected uploaded key to exist: {raw_key}"
    print(f"PASS: object_exists('{raw_key}') == True")

    # Step 5: Amazon Transcribe (hi-IN + en-US)
    _step(5, "Amazon Transcribe (hi-IN + en-US)")
    t0 = time.monotonic()
    result = transcribe_service.transcribe(
        job_id=job_id,
        media_key=raw_key,
        media_format=media_format,
        timeout_seconds=args.timeout,
    )
    elapsed = time.monotonic() - t0
    expected_raw_key = f"transcripts/{job_id}.json"
    assert result.raw_key == expected_raw_key, f"Unexpected raw_key: {result.raw_key}"
    assert s3_service.object_exists(result.raw_key) is True, f"Transcript JSON missing in S3: {result.raw_key}"
    assert len(result.segments) > 0, "Transcribe returned 0 segments"
    print(f"PASS: Completed in {elapsed:.1f}s | Language: {result.language} | Raw Key: {result.raw_key}")
    print(f"Segments ({len(result.segments)}):")
    for seg in result.segments:
        print(f"  [{seg.start:6.2f}s - {seg.end:6.2f}s] {seg.text}")

    # Steps 6-8: FFmpeg download, frame extraction, URL checks, guaranteed cleanup
    local_dir.mkdir(parents=True, exist_ok=True)
    probe_frame_path = local_dir / f"probe_{job_id}.jpg"
    sample_frame_ref = None
    all_keys: dict[str, str] = {}

    try:
        # Step 6: Download source once
        _step(6, "FFmpeg download_source")
        t0 = time.monotonic()
        downloaded = ffmpeg_service.download_source(job_id, local_dir=local_dir)
        assert downloaded.exists(), f"Downloaded file missing: {downloaded}"
        downloaded_size = downloaded.stat().st_size
        assert downloaded_size == size_bytes, (
            f"Downloaded size mismatch: expected {size_bytes}, got {downloaded_size}"
        )
        print(f"PASS: Downloaded {downloaded.name} ({downloaded_size:,} bytes) in {time.monotonic() - t0:.2f}s")

        # Step 7: Extract frames across all 3 lag directions
        _step(7, "FFmpeg extract_window_frames (vague, past, future)")
        if args.anchor is not None:
            anchor = min(max(args.anchor, 0.0), max(0.0, duration - 1.0))
            reason = "manual --anchor override"
        else:
            anchor, reason = _pick_anchor_timestamp(result.segments, duration)
        print(f"Anchor timestamp: {anchor:.2f}s ({reason})")

        for direction in ("vague", "past", "future"):
            t0 = time.monotonic()
            refs = ffmpeg_service.extract_window_frames(
                job_id=job_id,
                video_path=downloaded,
                center_seconds=anchor,
                direction=direction,
                count=6,
            )
            assert len(refs) > 0, f"No frames extracted for direction='{direction}'"
            for ref in refs:
                assert expected_frame_re.match(ref.key), f"Bad frame key format: {ref.key}"
                assert s3_service.object_exists(ref.key) is True, f"Frame missing in S3: {ref.key}"
                all_keys[ref.key] = direction
                if sample_frame_ref is None:
                    sample_frame_ref = ref
            keys_str = ", ".join(ref.key.rsplit("/", 1)[-1] for ref in refs)
            print(f"  {direction:<6}: {len(refs)} frames in {time.monotonic() - t0:.2f}s -> [{keys_str}]")

        assert sample_frame_ref is not None
        print(f"PASS: {len(all_keys)} unique keyframes verified in S3 under frames/{job_id}/")

        # Verify dimensions via ffprobe on one downloaded JPEG
        s3_service.download_file(sample_frame_ref.key, probe_frame_path)
        fw, fh, _ = _probe_media(probe_frame_path)
        longest = max(fw, fh)
        assert longest <= 768, f"Frame exceeded 768 px longest side: {fw}x{fh}"
        print(f"PASS: Sample frame {sample_frame_ref.key} dimensions = {fw}x{fh} (longest side {longest} px <= 768)")

        # Verify presigned GET URL works over HTTPS
        frame_url = s3_service.presign_get(sample_frame_ref.key, expires_in=900)
        video_url = s3_service.presign_get(raw_key, expires_in=900)
        with httpx.Client(timeout=30.0) as client:
            get_resp = client.get(frame_url)
        assert get_resp.status_code == 200, f"Presigned GET failed with HTTP {get_resp.status_code}"
        resp_ct = get_resp.headers.get("Content-Type", "")
        assert "image/jpeg" in resp_ct.lower(), f"Unexpected Content-Type for frame: {resp_ct!r}"
        assert len(get_resp.content) > 0, "Presigned GET returned empty JPEG body"
        print(f"PASS: Presigned GET returned HTTP 200 ({len(get_resp.content):,} bytes, {resp_ct})")

        print("\nOpen these URLs in Chrome to visually verify (expire in 15 min):")
        print(f"  Frame URL : {frame_url}")
        print(f"  Video URL : {video_url}")
    finally:
        if probe_frame_path.exists():
            probe_frame_path.unlink(missing_ok=True)
        # Step 8: Guaranteed local cleanup
        _step(8, "FFmpeg cleanup (guaranteed)")
        ffmpeg_service.cleanup(job_id, local_dir=local_dir)
        for ext in (".mp4", ".mov"):
            assert not (local_dir / f"{job_id}{ext}").exists(), f"Leftover video found for {job_id}{ext}"
        assert not (local_dir / f"andaaz_frames_{job_id}").exists(), "Leftover frame scratch dir found"
        print("PASS: Temp video and scratch directory removed")

    print("\nALL E2E AWS CHECKS PASSED")
    print("\nTest artifacts kept in S3 for inspection. To remove them later:")
    print(f"  aws s3 rm s3://{settings.s3_bucket}/{raw_key}")
    print(f"  aws s3 rm s3://{settings.s3_bucket}/{result.raw_key}")
    print(f"  aws s3 rm s3://{settings.s3_bucket}/frames/{job_id}/ --recursive")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
