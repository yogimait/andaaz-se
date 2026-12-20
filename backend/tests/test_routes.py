"""HTTP contract checks against the live app in stub mode.

Run from backend/:  pytest -q
Every route in backend/docs/API.md is exercised here.
"""

import pytest
from fastapi.testclient import TestClient

from config import get_settings
from main import app
from services import job_store

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_state():
    job_store.configure(job_store.MemoryStore())
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def presign(content_type: str = "video/mp4", size_bytes: int = 1024) -> dict:
    response = client.post(
        "/api/uploads/presign",
        json={"filename": "halwa.mp4", "content_type": content_type, "size_bytes": size_bytes},
    )
    return response


def test_presign_issues_job_and_key():
    response = presign()
    assert response.status_code == 200
    body = response.json()
    assert body["status"] is True
    data = body["data"]
    assert data["s3_key"] == f"raw/{data['job_id']}.mp4"
    assert data["method"] == "PUT"
    assert data["expires_in"] == 900
    assert data["job_id"] in data["upload_url"]


def test_presign_rejects_bad_type():
    response = presign(content_type="application/pdf")
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_presign_rejects_oversize():
    response = presign(size_bytes=200 * 1024 * 1024)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_process_unknown_job():
    response = client.post("/api/jobs/nope/process")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "JOB_NOT_FOUND"


def test_process_without_upload():
    job_id = presign().json()["data"]["job_id"]
    response = client.post(f"/api/jobs/{job_id}/process")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "MEDIA_NOT_FOUND"


def test_full_stub_flow():
    job_id = presign().json()["data"]["job_id"]

    upload = client.put(f"/api/dev/uploads/{job_id}", content=b"fake-mp4-bytes")
    assert upload.status_code == 200

    started = client.post(f"/api/jobs/{job_id}/process")
    assert started.status_code == 202
    assert started.json()["data"] == {"job_id": job_id, "status": "TRANSCRIBING", "progress": 20}

    body = client.get(f"/api/jobs/{job_id}").json()
    assert body["status"] is True
    job = body["data"]
    assert job["status"] == "COMPLETED"
    assert job["progress"] == 100
    assert job["recipe"]["recipe_title"] == "Gajar ka Halwa"
    assert job["video_url"].endswith(f"/api/dev/media/{job_id}")
    assert job["recipe"]["ingredients"][0]["visual_evidence_frame_url"].startswith(f"http://testserver/api/dev/frames/{job_id}/")
    assert job["recipe"]["steps"][0]["checkpoints"][0]["frame_url"].startswith(f"http://testserver/api/dev/frames/{job_id}/")

    video = client.get(f"/api/dev/media/{job_id}")
    assert video.status_code == 200
    assert video.content == b"fake-mp4-bytes"

    frame = client.get(job["recipe"]["ingredients"][0]["visual_evidence_frame_url"])
    assert frame.status_code == 200
    assert frame.headers["content-type"] == "image/jpeg"


def test_process_is_idempotent():
    job_id = presign().json()["data"]["job_id"]
    client.put(f"/api/dev/uploads/{job_id}", content=b"x")
    client.post(f"/api/jobs/{job_id}/process")

    again = client.post(f"/api/jobs/{job_id}/process")
    assert again.status_code == 202
    assert again.json()["data"]["status"] == "COMPLETED"


def test_samples_are_seeded_and_askable():
    samples = client.get("/api/samples").json()["data"]
    assert len(samples) == 2
    assert {sample["job_id"] for sample in samples} == {"sample-gajar-halwa", "sample-masala-chai"}
    assert all(sample["status"] == "COMPLETED" for sample in samples)
    assert all(sample["thumbnail_url"].startswith("http://testserver/api/dev/frames/") for sample in samples)

    job = client.get("/api/jobs/sample-gajar-halwa").json()["data"]
    assert job["status"] == "COMPLETED"
    assert job["recipe"]["recipe_title"] == "Gajar ka Halwa"

    answer = client.post(
        "/api/recipes/sample-gajar-halwa/ask",
        json={"question": "Should I add milk now?"},
    )
    assert answer.status_code == 200
    data = answer.json()["data"]
    assert data["answer"]
    assert data["citations"][0]["frame_url"].startswith("http://testserver/api/dev/frames/sample-gajar-halwa/")


def test_ask_before_completion():
    job_id = presign().json()["data"]["job_id"]
    response = client.post(f"/api/recipes/{job_id}/ask", json={"question": "When do I add milk?"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "JOB_NOT_READY"


def test_unknown_route_and_job_are_enveloped():
    missing = client.get("/api/jobs/unknown")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "JOB_NOT_FOUND"

    bogus = client.get("/nope")
    assert bogus.status_code == 404
    assert bogus.json()["error"]["code"] == "NOT_FOUND"
