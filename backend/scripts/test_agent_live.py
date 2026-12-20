r"""Standalone live test for Andaaz Se's AI & Agent lane (run_recipe_extraction + answer).

Runs against the real Amazon Nova API (`NOVA_API_KEY`) without touching pytest.
From backend/:

    python scripts/test_agent_live.py --video videos/sample.mp4
    python scripts/test_agent_live.py --video videos/sample.mp4 --s3   # use real S3 bucket
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv

load_dotenv(BACKEND_DIR / ".env", override=False)

from agent import answer, run_recipe_extraction
from models.job import TranscriptSegment
from services import s3_service

DEFAULT_VIDEO = (
    BACKEND_DIR
    / "videos"
    / "Paneer Bhurji Shorts YouTubeShorts PaneerRecipe PaneerBhurji.mp4"
)

DEFAULT_TRANSCRIPT = [
    TranscriptSegment(start=2.0, end=6.0, text="Ab kadhai mein thoda sa tel daalenge"),
    TranscriptSegment(start=8.0, end=13.0, text="Isme pyaz aur tamatar daal diya"),
    TranscriptSegment(start=16.0, end=21.0, text="Thoda sa namak aur haldi andaze se daalo"),
    TranscriptSegment(start=25.0, end=31.0, text="Jab tel alag hone lage tab paneer daalenge"),
]


def _install_local_s3_shim(frame_dir: Path) -> None:
    """Shim s3_service upload_file/download_file locally so live Nova runs work without S3."""

    def local_upload(local_path: Path, key: str, content_type: str) -> str:
        dest = frame_dir / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(local_path, dest)
        return key

    def local_download(key: str, local_path: Path) -> Path:
        src = frame_dir / key
        local_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, local_path)
        return local_path

    s3_service.upload_file = local_upload  # type: ignore[assignment]
    s3_service.download_file = local_download  # type: ignore[assignment]


def main() -> None:
    parser = argparse.ArgumentParser(description="Live test for Andaaz Se Nova agent.")
    parser.add_argument(
        "--video",
        type=Path,
        default=DEFAULT_VIDEO,
        help="Path to a local cooking .mp4/.mov file.",
    )
    parser.add_argument(
        "--job-id",
        default=f"live-{uuid.uuid4().hex[:8]}",
        help="Job ID to tag extracted frames.",
    )
    parser.add_argument(
        "--question",
        default="How much salt should I add and when do I add the main ingredient?",
        help="Follow-up question for qa_agent.answer.",
    )
    parser.add_argument(
        "--s3",
        action="store_true",
        help="Use real S3 for frame upload/download instead of local temp storage.",
    )
    args = parser.parse_args()

    if not os.getenv("NOVA_API_KEY"):
        raise SystemExit("ERROR: NOVA_API_KEY is not set in environment or backend/.env")

    if not args.video.exists():
        raise SystemExit(f"ERROR: Video file not found: {args.video}")

    with tempfile.TemporaryDirectory() as tmpdir:
        if not args.s3:
            _install_local_s3_shim(Path(tmpdir))

        print(f"Running run_recipe_extraction for job_id={args.job_id} on {args.video.name}...")
        result = run_recipe_extraction(
            job_id=args.job_id,
            transcript=DEFAULT_TRANSCRIPT,
            video_path=args.video,
        )

        print("\n=== Agent Logs ===")
        for entry in result.agent_logs:
            print(f"  [{entry.at.isoformat()}] {entry.tool}: {entry.detail}")

        print("\n=== Extracted AndaazRecipe ===")
        print(json.dumps(result.recipe, indent=2, ensure_ascii=False))

        print(f"\n=== QA Check: {args.question} ===")
        qa_res = answer(args.job_id, result.recipe, args.question)
        print("Answer:", qa_res.answer)
        for cit in qa_res.citations:
            print(f"  Citation @ {cit.timestamp_seconds}s ({cit.frame_key}): {cit.quote}")


if __name__ == "__main__":
    main()
