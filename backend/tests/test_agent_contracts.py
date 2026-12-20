"""Contract and unit tests for backend/models/recipe.py and backend/agent/."""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from agent import (
    AgentModelFailed,
    AgentOutputInvalid,
    AnswerResult,
    BedrockFailed,
    Citation,
    RecipeResult,
    answer,
    run_recipe_extraction,
)
from agent.orchestrator import AgentModelFailed as OrchestratorModelFailed
from agent.orchestrator import AgentOutputInvalid as OrchestratorOutputInvalid
from agent.qa_agent import BedrockFailed as QABedrockFailed
from agent.tools import create_agent_tools
from models.job import AgentLog, TranscriptSegment
from models.recipe import AndaazRecipe

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_mock_recipe_validates_against_andaaz_recipe():
    raw = json.loads((BACKEND_ROOT / "mocks" / "mock_recipe.json").read_text(encoding="utf-8"))
    recipe = AndaazRecipe.model_validate(raw)
    assert recipe.recipe_title == "Gajar ka Halwa"
    assert len(recipe.ingredients) == 4
    assert len(recipe.steps) == 2
    assert len(recipe.raw_transcript_comparison) == 2


def test_zero_bedrock_imports_in_backend_agent():
    agent_dir = BACKEND_ROOT / "agent"
    for py_file in agent_dir.glob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        assert "bedrock-runtime" not in text
        assert "BedrockModel" not in text


def test_exact_signatures_and_exceptions():
    sig_extract = inspect.signature(run_recipe_extraction)
    assert list(sig_extract.parameters.keys()) == ["job_id", "transcript", "video_path"]

    sig_answer = inspect.signature(answer)
    assert list(sig_answer.parameters.keys()) == ["job_id", "recipe", "question"]

    assert AgentModelFailed is OrchestratorModelFailed
    assert AgentOutputInvalid is OrchestratorOutputInvalid
    assert BedrockFailed is QABedrockFailed
    assert issubclass(AgentModelFailed, Exception)
    assert issubclass(AgentOutputInvalid, Exception)
    assert issubclass(BedrockFailed, Exception)


def test_tools_and_agent_logs_with_mocked_services(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVA_API_KEY", "test-nova-key")
    monkeypatch.setenv("NOVA_MODEL_ID", "nova-2-lite-v1")

    video_path = tmp_path / "job-123.mp4"
    video_path.write_bytes(b"fake-video")

    transcript = [
        TranscriptSegment(start=6.2, end=9.1, text="ab isme thoda sa namak daalenge"),
        TranscriptSegment(start=55.0, end=60.0, text="jab tak kacchapan chala jaye"),
    ]

    # Fake services.ffmpeg_service and services.s3_service
    ffmpeg_mod = ModuleType("services.ffmpeg_service")
    ffmpeg_calls = []

    def fake_extract(job_id, video_path, center_seconds, direction, count=6):
        ffmpeg_calls.append((job_id, video_path, center_seconds, direction, count))
        return [
            SimpleNamespace(
                timestamp_seconds=center_seconds,
                key=f"frames/{job_id}/t_{int(center_seconds)}.jpg",
            )
        ]

    ffmpeg_mod.extract_window_frames = fake_extract

    s3_mod = ModuleType("services.s3_service")
    s3_downloads = []

    def fake_download(key: str, local_path: Path) -> Path:
        s3_downloads.append(key)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        local_path.write_bytes(b"\xff\xd8\xff\xd9")
        return local_path

    s3_mod.download_file = fake_download

    import services as services_pkg

    monkeypatch.setitem(sys.modules, "services.ffmpeg_service", ffmpeg_mod)
    monkeypatch.setitem(sys.modules, "services.s3_service", s3_mod)
    monkeypatch.setattr(services_pkg, "ffmpeg_service", ffmpeg_mod, raising=False)
    monkeypatch.setattr(services_pkg, "s3_service", s3_mod, raising=False)

    # Mock OpenAI client for inspect_frames_with_nova
    mock_nova_resp = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "action_found": True,
                            "best_frame_key": "frames/job-123/t_6.jpg",
                            "best_timestamp_sec": 6.0,
                            "estimated_metric_value": 3.5,
                            "metric_unit": "g",
                            "confidence_score": 0.72,
                            "visual_state": "Pinch of salt added",
                            "reasoning": "Salt visible on spoon.",
                        }
                    )
                )
            )
        ]
    )
    mock_openai = MagicMock()
    mock_openai.chat.completions.create.return_value = mock_nova_resp

    agent_logs: list[AgentLog] = []
    tools = create_agent_tools("job-123", transcript, video_path, agent_logs)
    get_transcript_tool, extract_frames_tool, inspect_nova_tool = tools

    # Invoke the 3 tools directly
    t_out = get_transcript_tool()
    assert len(t_out) == 2
    assert t_out[0]["text"] == "ab isme thoda sa namak daalenge"

    f_out = extract_frames_tool(center_seconds=6.2, direction="future", count=6)
    assert f_out == [{"timestamp_seconds": 6.2, "key": "frames/job-123/t_6.jpg"}]
    assert ffmpeg_calls == [("job-123", video_path, 6.2, "future", 6)]

    with patch("agent.tools.OpenAI", return_value=mock_openai) as mock_openai_cls:
        v_out = inspect_nova_tool(
            frame_s3_keys=["frames/job-123/t_6.jpg"],
            question="The cook said 'ab isme thoda sa namak daalenge' at 6.2s. How much salt was added?",
        )

    mock_openai_cls.assert_called_once_with(
        api_key="test-nova-key",
        base_url="https://api.nova.amazon.com/v1",
    )
    assert s3_downloads == ["frames/job-123/t_6.jpg"]
    assert json.loads(v_out)["estimated_metric_value"] == 3.5
    assert [log.tool for log in agent_logs] == [
        "get_timestamped_transcript",
        "extract_window_frames",
        "inspect_frames_with_nova",
    ]


def test_resolve_nova_model_id_ignores_bedrock_prefixes(monkeypatch):
    from agent.tools import _resolve_nova_model_id

    monkeypatch.delenv("NOVA_MODEL_ID", raising=False)
    monkeypatch.setenv("BEDROCK_MODEL_ID", "us.amazon.nova-pro-v1:0")
    assert _resolve_nova_model_id() == "nova-pro-v1"

    monkeypatch.setenv("BEDROCK_MODEL_ID", "amazon.nova-pro-v1:0")
    assert _resolve_nova_model_id() == "nova-pro-v1"

    monkeypatch.setenv("BEDROCK_MODEL_ID", "nova-lite-v1")
    assert _resolve_nova_model_id() == "nova-lite-v1"

    monkeypatch.setenv("NOVA_MODEL_ID", "nova-2-lite-v1")
    assert _resolve_nova_model_id() == "nova-2-lite-v1"


def test_run_recipe_extraction_returns_recipe_result_and_handles_errors(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVA_API_KEY", "test-nova-key")
    raw_recipe = json.loads((BACKEND_ROOT / "mocks" / "mock_recipe.json").read_text(encoding="utf-8"))
    validated = AndaazRecipe.model_validate(raw_recipe)
    transcript = [TranscriptSegment(start=8.4, end=12.0, text="ek kilo gajar")]
    video_path = tmp_path / "sample.mp4"

    # Success path
    async def fake_structured_output(output_model, prompt, system_prompt=None, **kwargs):
        yield {"output": validated}

    mock_model = MagicMock()
    mock_model.structured_output = fake_structured_output
    mock_agent = MagicMock(return_value="Verified recipe analysis")

    with (
        patch("agent.orchestrator.NovaAPIModel", return_value=mock_model),
        patch("agent.orchestrator.Agent", return_value=mock_agent),
    ):
        res = run_recipe_extraction("sample-gajar-halwa", transcript, video_path)

    assert isinstance(res, RecipeResult)
    assert res.recipe == validated.model_dump()
    assert isinstance(res.agent_logs, list)

    # Invalid structured output -> AgentOutputInvalid
    async def bad_structured_output(output_model, prompt, system_prompt=None, **kwargs):
        yield {"output": {"invalid": "schema"}}

    mock_bad_model = MagicMock()
    mock_bad_model.structured_output = bad_structured_output

    with (
        patch("agent.orchestrator.NovaAPIModel", return_value=mock_bad_model),
        patch("agent.orchestrator.Agent", return_value=mock_agent),
        pytest.raises(AgentOutputInvalid),
    ):
        run_recipe_extraction("sample-gajar-halwa", transcript, video_path)

    # Model failure -> AgentModelFailed
    mock_err_agent = MagicMock(side_effect=RuntimeError("Nova API timeout"))
    with (
        patch("agent.orchestrator.NovaAPIModel", return_value=mock_model),
        patch("agent.orchestrator.Agent", return_value=mock_err_agent),
        pytest.raises(AgentModelFailed),
    ):
        run_recipe_extraction("sample-gajar-halwa", transcript, video_path)


def test_qa_agent_answer_and_bedrock_failed(monkeypatch):
    monkeypatch.setenv("NOVA_API_KEY", "test-nova-key")
    raw_recipe = json.loads((BACKEND_ROOT / "mocks" / "mock_recipe.json").read_text(encoding="utf-8"))

    mock_qa_output = {
        "answer": "Cook until carrots are glossy and raw smell is gone.",
        "citations": [
            {
                "timestamp_seconds": 58.0,
                "frame_key": "frames/sample-gajar-halwa/t_58.jpg",
                "quote": "jab tak kacchapan chala jaye",
            }
        ],
    }

    async def fake_structured_output(output_model, prompt, system_prompt=None, **kwargs):
        yield {"output": mock_qa_output}

    mock_model = MagicMock()
    mock_model.structured_output = fake_structured_output

    with patch("agent.qa_agent.NovaAPIModel", return_value=mock_model):
        res = answer("sample-gajar-halwa", raw_recipe, "When are the carrots done?")

    assert isinstance(res, AnswerResult)
    assert len(res.citations) == 1
    assert isinstance(res.citations[0], Citation)
    assert res.citations[0].frame_key == "frames/sample-gajar-halwa/t_58.jpg"

    async def failing_structured_output(output_model, prompt, system_prompt=None, **kwargs):
        raise RuntimeError("502 Bad Gateway")
        yield  # pragma: no cover

    mock_err_model = MagicMock()
    mock_err_model.structured_output = failing_structured_output

    with (
        patch("agent.qa_agent.NovaAPIModel", return_value=mock_err_model),
        pytest.raises(BedrockFailed),
    ):
        answer("sample-gajar-halwa", raw_recipe, "When are the carrots done?")
