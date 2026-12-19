"""End-to-end smoke test against a running backend (stub mode).

    uvicorn main:app --port 8000
    python scripts/smoke.py                      # defaults to 127.0.0.1:8000

Covers every contract route plus the error paths in backend/docs/Testing.md.
Exits non-zero if any check fails. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request

PASSED: list[str] = []
FAILED: list[str] = []


def resolve(base: str, url: str) -> str:
    return url if url.startswith("http") else f"{base}{url}"


def request(method: str, url: str, json_body: dict | None = None, raw: bytes | None = None):
    data = None
    headers = {}
    if json_body is not None:
        data = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json"
    elif raw is not None:
        data = raw
        headers["Content-Type"] = "video/mp4"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.status, _body(response.read()), response.headers
    except urllib.error.HTTPError as exc:
        return exc.code, _body(exc.read()), exc.headers


def _body(raw: bytes):
    try:
        return json.loads(raw)
    except Exception:  # binary payloads: video, JPEG
        return raw


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASSED.append(name)
        print(f"PASS  {name}")
    else:
        FAILED.append(name)
        print(f"FAIL  {name}  {detail}")


def envelope_ok(status: int, body: dict) -> bool:
    return (
        isinstance(body, dict)
        and body.get("status") is True
        and body.get("statusCode") == status
        and "data" in body
    )


def envelope_error(status: int, body: dict, code: str) -> bool:
    return (
        isinstance(body, dict)
        and body.get("status") is False
        and body.get("statusCode") == status
        and body.get("error", {}).get("code") == code
        and bool(body.get("message"))
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    base = parser.parse_args().base.rstrip("/")

    status, body, _ = request("GET", f"{base}/health")
    check("health 200 envelope", status == 200 and envelope_ok(status, body), str(body))
    check("health reports stub mode", body.get("data", {}).get("ok") is True)

    status, body, _ = request("GET", f"{base}/")
    check("root 200 envelope", status == 200 and envelope_ok(status, body), str(body))

    status, body, _ = request("GET", f"{base}/nope")
    check("unknown route enveloped 404", envelope_error(status, body, "NOT_FOUND"), str(body))

    status, body, _ = request("PUT", f"{base}/health")
    check("wrong method enveloped 405", envelope_error(status, body, "METHOD_NOT_ALLOWED"), str(body))

    status, body, _ = request(
        "POST",
        f"{base}/api/uploads/presign",
        {"filename": "a.pdf", "content_type": "application/pdf", "size_bytes": 1024},
    )
    check("presign rejects type 415", envelope_error(status, body, "UNSUPPORTED_MEDIA_TYPE"), str(body))

    status, body, _ = request(
        "POST",
        f"{base}/api/uploads/presign",
        {"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 200 * 1024 * 1024},
    )
    check("presign rejects size 413", envelope_error(status, body, "FILE_TOO_LARGE"), str(body))

    status, body, _ = request("POST", f"{base}/api/uploads/presign", {"filename": "a.mp4"})
    check(
        "presign rejects missing field 422",
        envelope_error(status, body, "VALIDATION_FAILED") and body["error"].get("details", {}).get("errors"),
        str(body),
    )

    status, body, _ = request(
        "POST",
        f"{base}/api/uploads/presign",
        {"filename": "halwa.mp4", "content_type": "video/mp4", "size_bytes": 18_874_368},
    )
    presign = body.get("data", {})
    job_id = presign.get("job_id", "")
    check("presign 200 envelope", status == 200 and envelope_ok(status, body), str(body))
    check("presign derives s3 key", presign.get("s3_key") == f"raw/{job_id}.mp4")
    check("presign returns upload target", bool(presign.get("upload_url")))

    status, body, _ = request("POST", f"{base}/api/jobs/nope/process")
    check("process unknown job 404", envelope_error(status, body, "JOB_NOT_FOUND"), str(body))

    status, body, _ = request("POST", f"{base}/api/jobs/{job_id}/process")
    check("process without upload 404", envelope_error(status, body, "MEDIA_NOT_FOUND"), str(body))

    status, body, _ = request("PUT", resolve(base, presign["upload_url"]), raw=b"smoke-video-bytes")
    check("stub upload accepted", status == 200 and envelope_ok(status, body), str(body))

    status, body, _ = request("POST", f"{base}/api/jobs/{job_id}/process")
    check(
        "process 202 TRANSCRIBING",
        status == 202 and body.get("data", {}).get("status") == "TRANSCRIBING",
        str(body),
    )

    job = None
    deadline = time.time() + 20
    while time.time() < deadline:
        status, body, _ = request("GET", f"{base}/api/jobs/{job_id}")
        job = body.get("data", {})
        if job.get("status") in {"COMPLETED", "FAILED"}:
            break
        time.sleep(0.5)

    check("job reaches COMPLETED", job and job.get("status") == "COMPLETED", str(job))
    check("completed job at 100", job and job.get("progress") == 100)
    check("recipe attached", bool(job and job.get("recipe", {}).get("recipe_title")))
    check("stage log chain ordered", job and [log["status"] for log in job["stage_logs"]] == [
        "QUEUED",
        "TRANSCRIBING",
        "TRANSCRIBING",
        "ANALYZING_VIDEO",
        "COMPLETED",
    ], str(job and job.get("stage_logs")))

    video_url = job.get("video_url") or ""
    status, _, headers = request("GET", resolve(base, video_url))
    check("video URL resolves", status == 200 and headers.get("Content-Type", "").startswith("video/"), video_url)

    ingredient = job["recipe"]["ingredients"][0]
    frame_url = ingredient.get("visual_evidence_frame_url") or ""
    status, _, headers = request("GET", resolve(base, frame_url))
    check(
        "frame URL resolves as jpeg",
        status == 200 and headers.get("Content-Type") == "image/jpeg",
        frame_url,
    )
    check("frame key prefix matches job", ingredient["visual_evidence_frame_key"].startswith(f"frames/{job_id}/"))

    status, body, _ = request("POST", f"{base}/api/jobs/{job_id}/process")
    check(
        "second process is idempotent",
        status == 202 and body.get("data", {}).get("status") == "COMPLETED",
        str(body),
    )

    status, body, _ = request("GET", f"{base}/api/samples")
    samples = body.get("data", [])
    check("samples 200 envelope", status == 200 and envelope_ok(status, body), str(body))
    check("two completed samples", len(samples) == 2 and all(s["status"] == "COMPLETED" for s in samples))
    status, _, headers = request("GET", resolve(base, samples[0]["thumbnail_url"]))
    check("sample thumbnail resolves", status == 200 and headers.get("Content-Type") == "image/jpeg")

    status, body, _ = request("GET", f"{base}/api/jobs/sample-gajar-halwa")
    check(
        "sample job opens completed",
        status == 200 and body.get("data", {}).get("status") == "COMPLETED",
        str(body),
    )

    status, body, _ = request("POST", f"{base}/api/recipes/{job_id}/ask", {"question": "Is it done?"})
    check("ask on completed job 200", status == 200 and envelope_ok(status, body), str(body))
    citations = body.get("data", {}).get("citations", [])
    check("answer has a citation", bool(body.get("data", {}).get("answer")) and len(citations) >= 1)
    if citations:
        status, _, _ = request("GET", resolve(base, citations[0]["frame_url"]))
        check("citation frame resolves", status == 200)

    status, body, _ = request("POST", f"{base}/api/uploads/presign", {
        "filename": "b.mp4", "content_type": "video/mp4", "size_bytes": 1024,
    })
    queued_id = body["data"]["job_id"]
    status, body, _ = request("POST", f"{base}/api/recipes/{queued_id}/ask", {"question": "Now?"})
    check("ask before completion 409", envelope_error(status, body, "JOB_NOT_READY"), str(body))

    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    if FAILED:
        print("FAILED:", ", ".join(FAILED))
    return 0 if not FAILED else 1


if __name__ == "__main__":
    raise SystemExit(main())
