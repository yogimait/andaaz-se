"""Contract fakes for the AWS lane and the agent lane.

Each fake implements the exact signatures in backend/docs/Integration-Contracts.md,
so a backend call with the wrong argument list fails with TypeError.
Tests use them to exercise USE_STUBS=false without AWS credentials.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, Literal

from models.job import AgentLog, TranscriptSegment

MOCKS = Path(__file__).resolve().parents[1] / "mocks"


class TranscribeJobFailed(Exception):
    pass


class TranscribeTimeout(Exception):
    pass


class AgentModelFailed(Exception):
    pass


class AgentOutputInvalid(Exception):
    pass


class FFmpegFailed(Exception):
    pass


class BedrockFailed(Exception):
    pass


@dataclass
class TranscriptResult:
    segments: list[TranscriptSegment]
    raw_key: str
    language: str | None


@dataclass
class FrameRef:
    timestamp_seconds: float
    key: str


@dataclass
class RecipeResult:
    recipe: dict[str, Any]
    agent_logs: list[AgentLog]


@dataclass
class Citation:
    timestamp_seconds: float
    frame_key: str
    quote: str


@dataclass
class AnswerResult:
    answer: str
    citations: list[Citation]


def build_fakes() -> SimpleNamespace:
    s3 = ModuleType("services.s3_service")
    s3.objects = set()
    s3.put_calls = []
    s3.get_calls = []

    def presign_put(key: str, content_type: str, expires_in: int = 900) -> str:
        s3.put_calls.append((key, content_type, expires_in))
        return f"https://fake-s3.test/{key}?put=1"

    def presign_get(key: str, expires_in: int = 900) -> str:
        s3.get_calls.append((key, expires_in))
        return f"https://fake-s3.test/{key}?get=1"

    def object_exists(key: str) -> bool:
        return key in s3.objects

    def upload_file(local_path: Path, key: str, content_type: str) -> str:
        s3.objects.add(key)
        return key

    def download_file(key: str, local_path: Path) -> Path:
        local_path.parent.mkdir(parents=True, exist_ok=True)
        local_path.write_bytes(b"fake")
        return local_path

    s3.presign_put = presign_put
    s3.presign_get = presign_get
    s3.object_exists = object_exists
    s3.upload_file = upload_file
    s3.download_file = download_file

    transcribe = ModuleType("services.transcribe_service")
    transcribe.TranscribeJobFailed = TranscribeJobFailed
    transcribe.TranscribeTimeout = TranscribeTimeout
    transcribe.calls = []
    transcribe.raise_error = None
    transcribe.TranscriptResult = TranscriptResult

    def do_transcribe(
        job_id: str,
        media_key: str,
        media_format: str = "mp4",
        timeout_seconds: int = 480,
    ) -> TranscriptResult:
        transcribe.calls.append((job_id, media_key, media_format, timeout_seconds))
        if transcribe.raise_error is not None:
            raise transcribe.raise_error
        return TranscriptResult(
            segments=[TranscriptSegment(start=6.2, end=9.1, text="ab isme thoda sa namak daalenge")],
            raw_key=f"transcripts/{job_id}.json",
            language="hi-IN",
        )

    transcribe.transcribe = do_transcribe

    ffmpeg = ModuleType("services.ffmpeg_service")
    ffmpeg.FFmpegFailed = FFmpegFailed
    ffmpeg.downloaded = []
    ffmpeg.cleaned = []
    ffmpeg.extract_calls = []
    ffmpeg.download_error = None
    ffmpeg.FrameRef = FrameRef

    def download_source(job_id: str, local_dir: Path = Path("/tmp")) -> Path:
        ffmpeg.downloaded.append(job_id)
        if ffmpeg.download_error is not None:
            raise ffmpeg.download_error
        return Path(local_dir) / f"{job_id}.mp4"

    def extract_window_frames(
        job_id: str,
        video_path: Path,
        center_seconds: float,
        direction: Literal["past", "future", "vague"],
        count: int = 6,
    ) -> list[FrameRef]:
        ffmpeg.extract_calls.append((job_id, center_seconds, direction, count))
        return [FrameRef(timestamp_seconds=center_seconds, key=f"frames/{job_id}/t_{int(center_seconds)}.jpg")]

    def cleanup(job_id: str, local_dir: Path = Path("/tmp")) -> None:
        ffmpeg.cleaned.append(job_id)

    ffmpeg.download_source = download_source
    ffmpeg.extract_window_frames = extract_window_frames
    ffmpeg.cleanup = cleanup

    agent_pkg = ModuleType("agent")

    orchestrator = ModuleType("agent.orchestrator")
    orchestrator.AgentModelFailed = AgentModelFailed
    orchestrator.AgentOutputInvalid = AgentOutputInvalid
    orchestrator.calls = []
    orchestrator.raise_error = None
    orchestrator.RecipeResult = RecipeResult

    def run_recipe_extraction(
        job_id: str,
        transcript: list[TranscriptSegment],
        video_path: Path,
    ) -> RecipeResult:
        orchestrator.calls.append((job_id, len(transcript), str(video_path)))
        if orchestrator.raise_error is not None:
            raise orchestrator.raise_error
        recipe = json.loads((MOCKS / "mock_recipe.json").read_text(encoding="utf-8"))
        recipe = json.loads(json.dumps(recipe).replace("frames/sample-gajar-halwa/", f"frames/{job_id}/"))
        return RecipeResult(
            recipe=recipe,
            agent_logs=[AgentLog(tool="extract_window_frames", detail=f"frames/{job_id}/t_42.jpg")],
        )

    orchestrator.run_recipe_extraction = run_recipe_extraction

    qa_agent = ModuleType("agent.qa_agent")
    qa_agent.BedrockFailed = BedrockFailed
    qa_agent.calls = []
    qa_agent.raise_error = None
    qa_agent.Citation = Citation
    qa_agent.AnswerResult = AnswerResult

    def answer(job_id: str, recipe: dict, question: str) -> AnswerResult:
        qa_agent.calls.append((job_id, question))
        if qa_agent.raise_error is not None:
            raise qa_agent.raise_error
        return AnswerResult(
            answer=f"Grounded answer for {recipe['recipe_title']}",
            citations=[Citation(timestamp_seconds=58.0, frame_key=f"frames/{job_id}/t_58.jpg", quote="jab tak kacchapan chala jaye")],
        )

    qa_agent.answer = answer

    agent_pkg.orchestrator = orchestrator
    agent_pkg.qa_agent = qa_agent

    return SimpleNamespace(
        s3=s3,
        transcribe=transcribe,
        ffmpeg=ffmpeg,
        orchestrator=orchestrator,
        qa=qa_agent,
        agent_pkg=agent_pkg,
    )


def install(monkeypatch) -> SimpleNamespace:
    """Register the fakes as the real modules for the duration of a test."""
    fakes = build_fakes()
    import services as services_pkg

    for name, module in {
        "s3_service": fakes.s3,
        "transcribe_service": fakes.transcribe,
        "ffmpeg_service": fakes.ffmpeg,
    }.items():
        monkeypatch.setitem(sys.modules, f"services.{name}", module)
        monkeypatch.setattr(services_pkg, name, module, raising=False)

    monkeypatch.setitem(sys.modules, "agent", fakes.agent_pkg)
    monkeypatch.setitem(sys.modules, "agent.orchestrator", fakes.orchestrator)
    monkeypatch.setitem(sys.modules, "agent.qa_agent", fakes.qa)
    return fakes
