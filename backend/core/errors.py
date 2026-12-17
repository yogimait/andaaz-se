"""Registered error codes. One registry, no inline code strings in routes."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ErrorSpec:
    status_code: int
    message: str


ERRORS: dict[str, ErrorSpec] = {
    "VALIDATION_FAILED": ErrorSpec(422, "Request validation failed."),
    "UNSUPPORTED_MEDIA_TYPE": ErrorSpec(415, "Only MP4 and MOV videos are accepted."),
    "FILE_TOO_LARGE": ErrorSpec(413, "Video exceeds the allowed size."),
    "MEDIA_NOT_FOUND": ErrorSpec(404, "Uploaded video not found in storage."),
    "JOB_NOT_FOUND": ErrorSpec(404, "Job not found."),
    "JOB_NOT_READY": ErrorSpec(409, "Recipe is not ready yet."),
    "PIPELINE_FAILED": ErrorSpec(500, "The processing pipeline failed."),
    "TRANSCRIBE_FAILED": ErrorSpec(502, "Amazon Transcribe job failed."),
    "BEDROCK_FAILED": ErrorSpec(502, "Bedrock model call failed."),
    "JOB_TIMEOUT": ErrorSpec(504, "Job exceeded the processing timeout."),
    "NOT_FOUND": ErrorSpec(404, "Resource not found."),
    "METHOD_NOT_ALLOWED": ErrorSpec(405, "Method not allowed."),
    "INTERNAL_ERROR": ErrorSpec(500, "Unexpected server error."),
}

# Starlette raises bare HTTPExceptions for routing; map the ones we expect.
STATUS_TO_CODE: dict[int, str] = {
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
}


class AppError(Exception):
    """Raise anywhere; the app handler turns it into an enveloped error response."""

    def __init__(self, code: str, message: str | None = None, details: dict | None = None):
        spec = ERRORS[code]  # unknown code is a programming error: fail loudly
        self.code = code
        self.status_code = spec.status_code
        self.message = message or spec.message
        self.details = details
        super().__init__(self.message)
