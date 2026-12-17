"""Real-mode (USE_STUBS=false) behavior checks.

Step 1: samples never fabricate documents in real mode.
Later steps add contract-fake wiring tests for the full real pipeline.
"""

import pytest
from fastapi.testclient import TestClient

from config import get_settings
from main import app
from services import job_store

client = TestClient(app)


@pytest.fixture()
def real_mode(monkeypatch):
    job_store.configure(job_store.MemoryStore())
    monkeypatch.setenv("USE_STUBS", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_real_mode_samples_do_not_seed_documents(real_mode):
    response = client.get("/api/samples")
    assert response.status_code == 200
    assert response.json()["data"] == []

    with pytest.raises(Exception) as caught:
        job_store.get_document("sample-gajar-halwa")
    assert getattr(caught.value, "code", None) == "JOB_NOT_FOUND"
