"""App factory, CORS origins and production route inventory."""

import pytest
from fastapi.testclient import TestClient

from config import get_settings
from main import create_app

PROD_ORIGIN = "https://main.d28s4aktp3n7b5.amplifyapp.com"
LOCAL_ORIGIN = "http://localhost:3000"

CONTRACT_PATHS = {
    "/",
    "/health",
    "/api/uploads/presign",
    "/api/jobs/{job_id}/process",
    "/api/jobs/{job_id}",
    "/api/samples",
    "/api/recipes/{job_id}/ask",
}


@pytest.fixture()
def make_app(monkeypatch):
    def _factory(**env_vars: str) -> TestClient:
        monkeypatch.setenv("FRONTEND_ORIGINS", f"{PROD_ORIGIN},{LOCAL_ORIGIN}")
        for key, value in env_vars.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()
        return TestClient(create_app())

    yield _factory
    get_settings.cache_clear()


def test_preflight_allows_production_and_local_origins(make_app):
    client = make_app(USE_STUBS="true")
    for origin in (PROD_ORIGIN, LOCAL_ORIGIN):
        response = client.options(
            "/api/uploads/presign",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin
        assert "POST" in response.headers["access-control-allow-methods"]


def test_allowed_origin_receives_cors_headers_on_get(make_app):
    client = make_app(USE_STUBS="true")
    response = client.get("/health", headers={"Origin": PROD_ORIGIN})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == PROD_ORIGIN
    assert "ETag" in response.headers["access-control-expose-headers"]


def test_disallowed_origin_gets_no_cors_headers(make_app):
    client = make_app(USE_STUBS="true")
    response = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers

    preflight = client.options(
        "/api/uploads/presign",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert preflight.status_code == 400
    assert "access-control-allow-origin" not in preflight.headers


def test_production_app_hides_dev_routes_and_exposes_contract_only(make_app):
    client = make_app(USE_STUBS="false")
    schema = client.get("/openapi.json").json()
    assert set(schema["paths"]) == CONTRACT_PATHS
    assert not any(path.startswith("/api/dev") for path in schema["paths"])

    response = client.put("/api/dev/uploads/some-id", content=b"x")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"

    health = client.get("/health").json()["data"]
    assert health["use_stubs"] is False


def test_stub_app_serves_dev_frame_but_keeps_it_out_of_schema(make_app):
    client = make_app(USE_STUBS="true")
    schema = client.get("/openapi.json").json()
    assert set(schema["paths"]) == CONTRACT_PATHS

    frame = client.get("/api/dev/frames/some-id/t_8.jpg")
    assert frame.status_code == 200
    assert frame.headers["content-type"] == "image/jpeg"
