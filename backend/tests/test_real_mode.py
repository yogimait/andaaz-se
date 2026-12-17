"""Real-mode (USE_STUBS=false) behavior against contract fakes.

Fakes implement the exact signatures in backend/docs/Integration-Contracts.md,
so a wiring mismatch raises TypeError instead of passing silently.
AWS itself is not exercised here; the first live run happens with real modules.
"""

import pytest
from fastapi.testclient import TestClient

from config import get_settings
from main import app
from models.job import AgentLog, TranscriptSegment
from services import job_store
from real_fakes import (
    AgentModelFailed,
    AgentOutputInvalid,
    BedrockFailed,
    FFmpegFailed,
    TranscribeJobFailed,
    TranscribeTimeout,
    install,
)

client = TestClient(app)


@pytest.fixture()
def real_mode(monkeypatch):
    job_store.configure(job_store.MemoryStore())
    monkeypatch.setenv("USE_STUBS", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def fakes(monkeypatch, real_mode):
    return install(monkeypatch)


def presign(content_type: str = "video/mp4") -> dict:
    response = client.post(
        "/api/uploads/presign",
        json={"filename": "halwa.mp4", "content_type": content_type, "size_bytes": 1024},
    )
    assert response.status_code == 200
    return response.json()["data"]


def start_job(fakes) -> tuple[str, str]:
    data = presign()
    fakes.s3.objects.add(data["s3_key"])  # simulate the browser's completed PUT
    return data["job_id"], data["s3_key"]


def test_real_mode_samples_do_not_seed_documents(fakes):
    response = client.get("/api/samples")
    assert response.status_code == 200
    assert response.json()["data"] == []


def test_real_presign_signs_with_s3_service(fakes):
    data = presign()
    assert data["upload_url"] == f"https://fake-s3.test/{data['s3_key']}?put=1"
    assert fakes.s3.put_calls == [(data["s3_key"], "video/mp4", 900)]


def test_real_process_requires_uploaded_media(fakes):
    data = presign()
    response = client.post(f"/api/jobs/{data['job_id']}/process")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "MEDIA_NOT_FOUND"


def test_real_pipeline_runs_through_contract_modules(fakes):
    job_id, s3_key = start_job(fakes)

    started = client.post(f"/api/jobs/{job_id}/process")
    assert started.status_code == 202
    assert started.json()["data"]["status"] == "TRANSCRIBING"

    job = client.get(f"/api/jobs/{job_id}").json()["data"]
    assert job["status"] == "COMPLETED"
    assert job["progress"] == 100
    assert job["recipe"]["recipe_title"] == "Gajar ka Halwa"
    assert job["video_url"] == f"https://fake-s3.test/{s3_key}?get=1"
    assert job["recipe"]["ingredients"][0]["visual_evidence_frame_url"].startswith(
        f"https://fake-s3.test/frames/{job_id}/"
    )
    assert [log["status"] for log in job["stage_logs"]] == [
        "QUEUED",
        "TRANSCRIBING",
        "TRANSCRIBING",
        "ANALYZING_VIDEO",
        "COMPLETED",
    ]
    assert fakes.transcribe.calls == [(job_id, s3_key, "mp4", 480)]
    assert fakes.ffmpeg.downloaded == [job_id]
    assert fakes.orchestrator.calls[0][:2] == (job_id, 1)
    assert fakes.ffmpeg.cleaned == [job_id]


def test_real_mov_upload_passes_matching_media_format(fakes):
    data = presign(content_type="video/quicktime")
    assert data["s3_key"].endswith(".mov")
    fakes.s3.objects.add(data["s3_key"])

    client.post(f"/api/jobs/{data['job_id']}/process")

    assert fakes.transcribe.calls[0][2] == "mov"
    assert client.get(f"/api/jobs/{data['job_id']}").json()["data"]["status"] == "COMPLETED"


def test_real_ask_uses_qa_agent_and_signs_citations(fakes):
    job_id, _ = start_job(fakes)
    client.post(f"/api/jobs/{job_id}/process")

    response = client.post(
        f"/api/recipes/{job_id}/ask",
        json={"question": "Should I add milk now?"},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["answer"] == "Grounded answer for Gajar ka Halwa"
    assert data["citations"][0]["frame_url"] == f"https://fake-s3.test/frames/{job_id}/t_58.jpg?get=1"
    assert fakes.qa.calls == [(job_id, "Should I add milk now?")]


def test_real_samples_lists_only_preexisting_completed_documents(fakes):
    assert client.get("/api/samples").json()["data"] == []

    # Simulate Gauru pre-baking one sample job in S3.
    job_store.create("sample-gajar-halwa", "raw/sample-gajar-halwa.mp4")
    job_store.complete(
        "sample-gajar-halwa",
        {"recipe_title": "Gajar ka Halwa", "ingredients": [], "steps": []},
        [TranscriptSegment(start=1.0, end=2.0, text="sample")],
        [AgentLog(tool="sample", detail="pre-baked")],
    )

    samples = client.get("/api/samples").json()["data"]
    assert [sample["job_id"] for sample in samples] == ["sample-gajar-halwa"]
    assert samples[0]["status"] == "COMPLETED"
    assert samples[0]["thumbnail_url"] == "https://fake-s3.test/frames/sample-gajar-halwa/t_8.jpg?get=1"

    job = client.get("/api/jobs/sample-gajar-halwa").json()["data"]
    assert job["video_url"] == "https://fake-s3.test/raw/sample-gajar-halwa.mp4?get=1"


@pytest.mark.parametrize(
    ("error", "code", "progress"),
    [
        (TranscribeJobFailed("job failed"), "TRANSCRIBE_FAILED", 20),
        (TranscribeTimeout("poll cap"), "JOB_TIMEOUT", 20),
        (AgentModelFailed("throttled"), "BEDROCK_FAILED", 55),
        (AgentOutputInvalid("schema"), "PIPELINE_FAILED", 55),
        (FFmpegFailed("decode"), "PIPELINE_FAILED", 55),
    ],
)
def test_real_pipeline_maps_failures_to_registered_codes(fakes, error, code, progress):
    if isinstance(error, FFmpegFailed):
        fakes.ffmpeg.download_error = error
    elif isinstance(error, (AgentModelFailed, AgentOutputInvalid)):
        fakes.orchestrator.raise_error = error
    else:
        fakes.transcribe.raise_error = error

    job_id, _ = start_job(fakes)
    client.post(f"/api/jobs/{job_id}/process")

    job = client.get(f"/api/jobs/{job_id}").json()["data"]
    assert job["status"] == "FAILED"
    assert job["error"]["code"] == code
    assert job["progress"] == progress
    assert job["recipe"] is None
    assert all(log["status"] != "COMPLETED" for log in job["stage_logs"])


def test_real_temp_video_cleaned_up_when_agent_and_ffmpeg_fail(fakes):
    fakes.orchestrator.raise_error = AgentModelFailed("boom")
    job_id, _ = start_job(fakes)
    client.post(f"/api/jobs/{job_id}/process")
    assert fakes.ffmpeg.cleaned == [job_id]


def test_real_qa_model_failure_becomes_bedrock_failed(fakes):
    job_id, _ = start_job(fakes)
    client.post(f"/api/jobs/{job_id}/process")
    fakes.qa.raise_error = BedrockFailed("throttled")

    response = client.post(f"/api/recipes/{job_id}/ask", json={"question": "Why did it stick?"})
    assert response.status_code == 502
    body = response.json()
    assert body["status"] is False
    assert body["statusCode"] == 502
    assert body["message"] == "Could not answer the question right now."
    assert body["error"]["code"] == "BEDROCK_FAILED"
    assert body["error"]["details"] == {"error": "BedrockFailed"}
