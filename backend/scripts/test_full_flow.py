"""
End-to-end live verification script for the full Andaaz Se pipeline.

Flow tested:
  1. GET  /health
  2. POST /api/uploads/presign
  3. PUT  <presigned S3 URL> (direct upload of real video bytes)
  4. POST /api/jobs/{job_id}/process
  5. GET  /api/jobs/{job_id} (poll until COMPLETED / FAILED)
  6. Verify AndaazRecipe fields, agent_logs, and presigned frame/video URLs
  7. POST /api/recipes/{job_id}/ask (grounded Q&A + citations)

Usage (from backend/ with uvicorn running on port 8000):
  python scripts/test_full_flow.py --video "videos/Paneer Bhurji Shorts YouTubeShorts PaneerRecipe PaneerBhurji.mp4"
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

# Prevent UnicodeEncodeError on Windows PowerShell when printing Devanagari (hi-IN)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def unwrap(payload: Any) -> dict[str, Any]:
    """Support both plain JSON and Yogi's {data: ...} route envelope."""
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        return payload["data"]
    return payload if isinstance(payload, dict) else {}


def step_header(num: int, title: str) -> None:
    print(f"\n[{num}/7] {title}")
    print("-" * 60)


def fail(msg: str, response: httpx.Response | None = None) -> None:
    print(f"FAIL: {msg}")
    if response is not None:
        print(f"  HTTP {response.status_code}: {response.text[:600]}")
    sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Andaaz Se Full-Flow E2E Test")
    parser.add_argument(
        "--base-url",
        default="http://localhost:8000",
        help="Running FastAPI base URL (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--video",
        default="videos/Paneer Bhurji Shorts YouTubeShorts PaneerRecipe PaneerBhurji.mp4",
        help="Path to a real .mp4 or .mov cooking video",
    )
    parser.add_argument(
        "--question",
        default="How do I know when it is cooked properly, and how much spice or oil is used?",
        help="Follow-up question for POST /api/recipes/{job_id}/ask",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="Max seconds to wait for pipeline completion (default: 300)",
    )
    parser.add_argument(
        "--save-json",
        default="full_flow_output.json",
        help="Where to save the final recipe JSON for inspection",
    )
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    video_path = Path(args.video)
    if not video_path.exists():
        fail(f"Video file not found: {video_path.resolve()}")

    ext = video_path.suffix.lower()
    if ext not in {".mp4", ".mov"}:
        fail(f"Unsupported video extension '{ext}'. Use .mp4 or .mov.")

    content_type = "video/mp4" if ext == ".mp4" else "video/quicktime"
    file_size = video_path.stat().st_size
    print(f"Target API : {base_url}")
    print(f"Test Video : {video_path} ({file_size / (1024 * 1024):.2f} MB, {content_type})")

    total_start = time.perf_counter()

    with httpx.Client(timeout=60.0) as client:
        # ------------------------------------------------------------------
        # 1. Health check
        # ------------------------------------------------------------------
        step_header(1, "Checking Backend Health (GET /health)")
        try:
            r = client.get(f"{base_url}/health")
        except httpx.ConnectError:
            fail(
                f"Cannot connect to {base_url}. Start FastAPI first:\n"
                "  uvicorn main:app --reload --port 8000"
            )
        if r.status_code != 200:
            fail("Health endpoint did not return 200", r)
        print(f"PASS: {r.status_code} {r.text[:200]}")

        # ------------------------------------------------------------------
        # 2. Request presigned S3 upload URL
        # ------------------------------------------------------------------
        step_header(2, "Requesting Presigned Upload URL (POST /api/uploads/presign)")
        presign_payload = {
            "filename": video_path.name,
            "content_type": content_type,
            "size_bytes": file_size,
        }
        r = client.post(f"{base_url}/api/uploads/presign", json=presign_payload)
        if r.status_code not in (200, 201):
            fail("Presign request failed", r)

        presign_data = unwrap(r.json())
        job_id = presign_data.get("job_id")
        upload_url = presign_data.get("upload_url") or presign_data.get("presigned_url")
        if not job_id or not upload_url:
            fail(f"Missing job_id or upload_url in response: {presign_data}")
        print(f"PASS: job_id = {job_id}")

        # ------------------------------------------------------------------
        # 3. Direct PUT of raw video bytes to Amazon S3
        # ------------------------------------------------------------------
        step_header(3, "Uploading Video Directly to Amazon S3 (HTTP PUT)")
        t0 = time.perf_counter()
        video_bytes = video_path.read_bytes()
        r = client.put(
            upload_url,
            content=video_bytes,
            headers={"Content-Type": content_type},
            timeout=180.0,
        )
        if r.status_code not in (200, 204):
            fail("Direct S3 PUT failed (check S3 CORS / Content-Type / SigV4)", r)
        print(
            f"PASS: Uploaded {len(video_bytes):,} bytes in {time.perf_counter() - t0:.1f}s "
            f"(ETag: {r.headers.get('etag', 'n/a')})"
        )

        # ------------------------------------------------------------------
        # 4. Trigger background processing pipeline
        # ------------------------------------------------------------------
        step_header(4, f"Starting Pipeline (POST /api/jobs/{job_id}/process)")
        r = client.post(f"{base_url}/api/jobs/{job_id}/process")
        if r.status_code not in (200, 201, 202):
            fail("Failed to start processing job", r)
        print(f"PASS: Pipeline accepted ({r.status_code})")

        # ------------------------------------------------------------------
        # 5. Poll job status until COMPLETED or FAILED
        # ------------------------------------------------------------------
        step_header(5, f"Polling Job Status (GET /api/jobs/{job_id})")
        poll_start = time.perf_counter()
        last_status = None
        job_doc: dict[str, Any] = {}

        while True:
            elapsed = time.perf_counter() - poll_start
            if elapsed > args.timeout:
                fail(f"Timed out after {args.timeout}s (last status: {last_status})")

            r = client.get(f"{base_url}/api/jobs/{job_id}")
            if r.status_code != 200:
                fail("Job polling returned non-200", r)

            job_doc = unwrap(r.json())
            status = job_doc.get("status")
            message = job_doc.get("message", "")

            if status != last_status:
                print(f"  [{elapsed:5.1f}s] status = {status}  {message}")
                last_status = status

            if status == "COMPLETED":
                print(f"PASS: Job COMPLETED in {elapsed:.1f}s")
                break
            if status == "FAILED":
                fail(f"Job FAILED: {json.dumps(job_doc.get('error') or job_doc, indent=2)}")

            time.sleep(3)

        # ------------------------------------------------------------------
        # 6. Validate recipe payload, agent logs, and presigned media URLs
        # ------------------------------------------------------------------
        step_header(6, "Validating Recipe Schema, Agent Logs & Presigned Media")
        recipe = job_doc.get("recipe") or {}
        ingredients = recipe.get("ingredients") or []
        steps = recipe.get("steps") or []
        comparisons = recipe.get("raw_transcript_comparison") or []
        agent_logs = job_doc.get("agent_logs") or []

        if not recipe or not ingredients or not steps:
            fail(f"Recipe is incomplete: keys={list(recipe.keys())}")

        print(f"  Title       : {recipe.get('recipe_title')}")
        print(f"  Region      : {recipe.get('cuisine_region')}")
        print(f"  Ingredients : {len(ingredients)}")
        print(f"  Steps       : {len(steps)}")
        print(f"  Comparisons : {len(comparisons)}")
        print(f"  Agent Logs  : {len(agent_logs)}")

        # Print first 3 ingredients as a quick sanity check
        print("\n  Sample Ingredients:")
        for ing in ingredients[:3]:
            print(
                f"    - \"{ing.get('raw_colloquial_phrase')}\" -> "
                f"{ing.get('estimated_metric_value')} {ing.get('metric_unit')} "
                f"{ing.get('standard_name')} (conf={ing.get('confidence_score')}, "
                f"t={ing.get('source_timestamp_seconds')}s)"
            )

        # Verify presigned video/frame URLs are reachable
        media_urls: list[tuple[str, str]] = []
        if job_doc.get("video_url"):
            media_urls.append(("video_url", job_doc["video_url"]))
        for ing in ingredients:
            if ing.get("visual_evidence_frame_url"):
                media_urls.append(("ingredient_frame", ing["visual_evidence_frame_url"]))
                break
        for st in steps:
            for cp in st.get("checkpoints") or []:
                if cp.get("frame_url"):
                    media_urls.append(("checkpoint_frame", cp["frame_url"]))
                    break
            if any(label == "checkpoint_frame" for label, _ in media_urls):
                break

        for label, url in media_urls:
            mr = client.get(url, headers={"Range": "bytes=0-1024"})
            if mr.status_code not in (200, 206):
                fail(f"Presigned {label} returned HTTP {mr.status_code}")
            print(f"  Media Check : {label} -> HTTP {mr.status_code} ({mr.headers.get('content-type')})")

        Path(args.save_json).write_text(
            json.dumps(job_doc, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"PASS: Full job response saved to {args.save_json}")

        # ------------------------------------------------------------------
        # 7. Test grounded Q&A endpoint ("Ask Dadi's Video")
        # ------------------------------------------------------------------
        step_header(7, f"Testing Ask Dadi Q&A (POST /api/recipes/{job_id}/ask)")
        r = client.post(
            f"{base_url}/api/recipes/{job_id}/ask",
            json={"question": args.question},
        )
        if r.status_code != 200:
            fail("Q&A endpoint failed", r)

        qa_data = unwrap(r.json())
        print(f"  Question  : {args.question}")
        print(f"  Answer    : {qa_data.get('answer')}")
        citations = qa_data.get("citations") or []
        print(f"  Citations : {len(citations)}")
        for c in citations:
            print(
                f"    - [{c.get('timestamp_seconds')}s] \"{c.get('quote')}\" "
                f"(frame={c.get('frame_url') or c.get('frame_key')})"
            )
        print("PASS: Q&A grounded response received")

    print("\n" + "=" * 60)
    print(f"ALL 7 FULL-FLOW CHECKS PASSED in {time.perf_counter() - total_start:.1f}s!")
    print("=" * 60)


if __name__ == "__main__":
    main()