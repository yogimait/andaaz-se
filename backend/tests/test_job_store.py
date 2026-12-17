"""Job document lifecycle, validated against the contract fixtures.

Run from backend/:  pytest -q
Contract: backend/docs/API.md, backend/docs/Data-Model.md
"""

import json
from datetime import timedelta
from pathlib import Path

import pytest

from core.errors import AppError
from models.job import AgentLog, JobDocument, JobState, TranscriptSegment, utcnow
from services import job_store

MOCKS = Path(__file__).resolve().parents[1] / "mocks"

RECIPE_FIELDS = {
    "recipe_title",
    "cuisine_region",
    "servings",
    "prep_time_minutes",
    "cook_time_minutes",
    "ingredients",
    "steps",
    "raw_transcript_comparison",
}
INGREDIENT_FIELDS = {
    "raw_colloquial_phrase",
    "standard_name",
    "estimated_metric_value",
    "metric_unit",
    "confidence_score",
    "source_timestamp_seconds",
    "visual_evidence_frame_key",
}


@pytest.fixture()
def store() -> job_store.MemoryStore:
    memory = job_store.MemoryStore()
    job_store.configure(memory)
    return memory


def load_mock(name: str) -> dict:
    return json.loads((MOCKS / name).read_text(encoding="utf-8"))


def test_create_is_idempotent(store):
    first = job_store.create("job-1")
    second = job_store.create("job-1")

    assert first.status is JobState.QUEUED
    assert first.progress == 0
    assert first.stage_logs[0].message == "Upload slot issued"
    assert second.created_at == first.created_at
    assert len(second.stage_logs) == 1


def test_status_transitions_advance_progress_and_logs(store):
    job_store.create("job-2")

    job_store.set_status("job-2", JobState.TRANSCRIBING, "transcribe started")
    doc = job_store.set_status("job-2", JobState.ANALYZING_VIDEO, "aligning cues")

    assert doc.progress == 55
    assert [log.status for log in doc.stage_logs] == [
        JobState.QUEUED,
        JobState.TRANSCRIBING,
        JobState.ANALYZING_VIDEO,
    ]
    assert doc.error is None
    assert doc.recipe is None


def test_failure_keeps_last_progress(store):
    job_store.create("job-3")
    job_store.set_status("job-3", JobState.TRANSCRIBING)

    failed = job_store.set_status(
        "job-3",
        JobState.FAILED,
        "transcribe job failed",
        {"code": "TRANSCRIBE_FAILED", "message": "job failed"},
    )

    assert failed.status is JobState.FAILED
    assert failed.progress == 20
    assert failed.error["code"] == "TRANSCRIBE_FAILED"


def test_complete_stores_recipe_transcript_and_logs(store):
    job_store.create("job-4")
    job_store.set_status("job-4", JobState.TRANSCRIBING)
    job_store.set_status("job-4", JobState.ANALYZING_VIDEO)

    recipe = load_mock("mock_recipe.json")
    segments = [TranscriptSegment(start=6.2, end=9.1, text="thoda sa namak")]
    agent_logs = [AgentLog(tool="extract_window_frames", detail="6 frames")]

    doc = job_store.complete("job-4", recipe, segments, agent_logs)

    assert doc.status is JobState.COMPLETED
    assert doc.progress == 100
    assert doc.recipe == recipe
    assert doc.raw_transcript[0].text == "thoda sa namak"
    assert doc.agent_logs[0].tool == "extract_window_frames"
    assert job_store.get_recipe("job-4") == recipe


def test_recipe_not_ready_before_completion(store):
    job_store.create("job-5")
    job_store.set_status("job-5", JobState.ANALYZING_VIDEO)

    with pytest.raises(AppError) as caught:
        job_store.get_recipe("job-5")
    assert caught.value.code == "JOB_NOT_READY"


def test_terminal_job_cannot_advance(store):
    job_store.create("job-6")
    job_store.complete("job-6", load_mock("mock_recipe.json"))

    with pytest.raises(ValueError):
        job_store.set_status("job-6", JobState.ANALYZING_VIDEO)
    with pytest.raises(ValueError):
        job_store.complete("job-6", {})


def test_unknown_job_raises_contract_error(store):
    with pytest.raises(AppError) as caught:
        job_store.get_document("missing")
    assert caught.value.code == "JOB_NOT_FOUND"
    assert caught.value.status_code == 404


def test_stale_job_becomes_failed(store):
    job_store.create("job-7")
    key = job_store.DOC_KEY.format(job_id="job-7")
    raw = store.get_json(key)
    raw["updated_at"] = (utcnow() - timedelta(seconds=999)).isoformat()
    store.put_json(key, raw)

    stale = job_store.fail_if_stale("job-7", timeout_seconds=600)

    assert stale.status is JobState.FAILED
    assert stale.error["code"] == "JOB_TIMEOUT"


def test_fresh_job_is_not_stale(store):
    job_store.create("job-8")
    doc = job_store.fail_if_stale("job-8", timeout_seconds=600)
    assert doc.status is JobState.QUEUED


def test_mock_recipe_matches_contract():
    recipe = load_mock("mock_recipe.json")
    assert set(recipe) == RECIPE_FIELDS

    frame_prefix = "frames/sample-gajar-halwa/"
    for ingredient in recipe["ingredients"]:
        assert set(ingredient) == INGREDIENT_FIELDS
        assert ingredient["visual_evidence_frame_key"].startswith(frame_prefix)
        assert 0.0 <= ingredient["confidence_score"] <= 1.0
        assert isinstance(ingredient["estimated_metric_value"], (int, float))

    assert [step["step_number"] for step in recipe["steps"]] == [1, 2]
    for step in recipe["steps"]:
        assert step["start_timestamp"] < step["end_timestamp"]
        for checkpoint in step["checkpoints"]:
            assert checkpoint["frame_key"].startswith(frame_prefix)


def test_mock_job_status_matches_contract():
    doc = JobDocument.model_validate(load_mock("mock_job_status.json"))

    assert doc.status is JobState.ANALYZING_VIDEO
    assert doc.progress == 55
    assert doc.recipe is None
    assert doc.error is None
    assert doc.stage_logs[0].status is JobState.QUEUED
    assert doc.stage_logs[-1].status is JobState.ANALYZING_VIDEO
    assert len(doc.raw_transcript) == 3
    assert doc.agent_logs[0].tool == "get_timestamped_transcript"
