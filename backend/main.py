"""Andaaz Se API entrypoint.

Run from backend/:  uvicorn main:app --reload
Contract: backend/docs/API.md
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.routes import dev, health, jobs, qa, samples, uploads
from config import Settings, get_settings
from core.errors import STATUS_TO_CODE, AppError
from core.response import fail
from services import media

logger = logging.getLogger("andaaz")


async def handle_app_error(_: Request, exc: AppError):
    return fail(exc.code, exc.message, exc.details)


async def handle_validation_error(_: Request, exc: RequestValidationError):
    details = {"errors": [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]}
    return fail("VALIDATION_FAILED", details=details)


async def handle_http_error(_: Request, exc: StarletteHTTPException):
    code = STATUS_TO_CODE.get(exc.status_code)
    if code:
        return fail(code)
    return fail("INTERNAL_ERROR", status_code=exc.status_code)


async def handle_unexpected(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return fail("INTERNAL_ERROR", details={"error": type(exc).__name__})


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title=settings.app_name, version=settings.version)

    @app.middleware("http")
    async def capture_base_url(request: Request, call_next):
        media.set_request_base_url(str(request.base_url))
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["ETag"],
    )

    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_error)
    app.add_exception_handler(Exception, handle_unexpected)

    app.include_router(health.router)
    app.include_router(uploads.router)
    app.include_router(jobs.router)
    app.include_router(samples.router)
    app.include_router(qa.router)

    if settings.use_stubs:
        app.include_router(dev.router)

    return app


app = create_app()
