"""Job document stored at recipes/{job_id}.json in S3.

One document per job: status while the pipeline runs, recipe when it ends.
See backend/docs/Data-Model.md.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class JobState(str, Enum):
    """Pipeline states, in order. The tracker UI keys off these exact strings."""

    QUEUED = "QUEUED"
    TRANSCRIBING = "TRANSCRIBING"
    ANALYZING_VIDEO = "ANALYZING_VIDEO"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


STATE_PROGRESS: dict[JobState, int] = {
    JobState.QUEUED: 0,
    JobState.TRANSCRIBING: 20,
    JobState.ANALYZING_VIDEO: 55,
    JobState.COMPLETED: 100,
}

TERMINAL_STATES: frozenset[JobState] = frozenset({JobState.COMPLETED, JobState.FAILED})


class StageLog(BaseModel):
    status: JobState
    at: datetime = Field(default_factory=utcnow)
    message: str = ""


class TranscriptSegment(BaseModel):
    """Parsed Transcribe audio_segments, one entry per utterance."""

    start: float
    end: float
    text: str


class AgentLog(BaseModel):
    """One Strands tool call, exported for the demo and the UI evidence panel."""

    at: datetime = Field(default_factory=utcnow)
    tool: str
    detail: str


class JobDocument(BaseModel):
    job_id: str
    s3_key: str | None = None
    status: JobState = JobState.QUEUED
    progress: int = 0
    stage_logs: list[StageLog] = Field(default_factory=list)
    recipe: dict | None = None
    raw_transcript: list[TranscriptSegment] | None = None
    agent_logs: list[AgentLog] = Field(default_factory=list)
    error: dict[str, str] | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATES
