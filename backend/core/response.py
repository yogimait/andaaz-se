"""The only place the API response envelope is built."""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse

from core.errors import ERRORS


def ok(data: Any = None, status_code: int = 200) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"status": True, "statusCode": status_code, "data": data},
    )


def fail(
    code: str,
    message: str | None = None,
    details: dict | None = None,
    status_code: int | None = None,
) -> JSONResponse:
    spec = ERRORS[code]
    status_code = status_code or spec.status_code
    error: dict[str, Any] = {"code": code}
    if details:
        error["details"] = details
    return JSONResponse(
        status_code=status_code,
        content={
            "status": False,
            "statusCode": status_code,
            "message": message or spec.message,
            "error": error,
        },
    )
