"""Contract checks: envelope shape and stage ordering.

Run from backend/:  pytest -q
Failures here mean the frozen contract in docs/API.md was broken.
"""

from fastapi.testclient import TestClient

from main import app
from models.job import STATE_PROGRESS, JobState

client = TestClient(app)


def test_health_envelope():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"status", "statusCode", "data"}
    assert body["status"] is True
    assert body["statusCode"] == 200
    assert body["data"]["ok"] is True


def test_unknown_route_is_enveloped():
    response = client.get("/definitely-not-a-route")
    assert response.status_code == 404
    body = response.json()
    assert body["status"] is False
    assert body["statusCode"] == 404
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["message"]


def test_job_states_are_ordered():
    ordered = [
        JobState.QUEUED,
        JobState.TRANSCRIBING,
        JobState.ANALYZING_VIDEO,
        JobState.COMPLETED,
    ]
    values = [STATE_PROGRESS[state] for state in ordered]
    assert values == sorted(values)
    assert values[0] == 0
    assert values[-1] == 100
    assert JobState.FAILED not in STATE_PROGRESS
