import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

SERVICE_ROOT = Path(__file__).resolve().parent.parent
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from agent.orchestrator import _ToolLogHook, run_andaaz_agent
from agent.qa_agent import answer_recipe_question
from agent.tools import (
    extract_window_frames,
    get_timestamped_transcript,
    inspect_frames_with_nova,
)
from models.recipe import AndaazRecipe, Ingredient, QAResponse, RecipeStep


def _sample_recipe() -> AndaazRecipe:
    return AndaazRecipe(
        dish_name="Gajar ka Halwa",
        prep_and_cook_estimate="35-45 mins",
        servings_estimate="4 servings",
        summary="A classic North Indian carrot pudding slow-cooked in ghee and milk. Rich, glossy, and aromatic.",
        ingredients=[
            Ingredient(
                name="Ghee",
                spoken_phrase="thoda sa ghee",
                estimated_quantity="~2 tbsp",
                confidence="high",
                visual_evidence="Two generous spoonfuls of melted ghee poured into the kadhai.",
                spoken_timestamp_sec=12.4,
                action_timestamp_sec=14.0,
                sync_offset_sec=1.6,
                evidence_frame_key="frames/demo/t_14.0.jpg",
            )
        ],
        steps=[
            RecipeStep(
                step_number=1,
                title="Sauté grated carrots",
                instruction="Heat ghee in a kadhai and sauté the grated carrots until glossy and fragrant.",
                original_quote="Ab kadhai mein thoda sa ghee daal dete hain",
                visual_checkpoint="Carrots turn bright orange-glossy and raw moisture evaporates.",
                start_sec=10.0,
                end_sec=45.0,
                action_timestamp_sec=44.0,
                sync_offset_sec=-2.0,
                keyframe_s3_key="frames/demo/t_44.0.jpg",
            )
        ],
        beginner_warnings=[
            "Do not cook on high heat or the milk may scorch.",
            "Stir continuously once the mixture thickens.",
            "Wait until moisture evaporates before adding sugar.",
        ],
    )


def test_zero_bedrock_references_in_agent_package():
    agent_dir = SERVICE_ROOT / "agent"
    for py_file in agent_dir.glob("*.py"):
        content = py_file.read_text(encoding="utf-8").lower()
        assert "bedrock" not in content, f"Unexpected Bedrock reference in {py_file.name}"


def test_get_timestamped_transcript_audio_segments(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_MODE", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))

    transcript_dir = tmp_path / "transcripts"
    transcript_dir.mkdir(parents=True)
    payload = {
        "results": {
            "audio_segments": [
                {
                    "start_time": "12.4",
                    "end_time": "18.1",
                    "transcript": "Ab kadhai mein thoda sa ghee daal dete hain",
                },
                {
                    "start_time": "44.0",
                    "end_time": "51.3",
                    "transcript": "Dekho gajar ka rang aisa ho jaye tab doodh daalna",
                },
            ]
        }
    }
    (transcript_dir / "job1.json").write_text(json.dumps(payload), encoding="utf-8")

    segments = get_timestamped_transcript("job1")
    assert segments == [
        {"start": 12.4, "end": 18.1, "text": "Ab kadhai mein thoda sa ghee daal dete hain"},
        {"start": 44.0, "end": 51.3, "text": "Dekho gajar ka rang aisa ho jaye tab doodh daalna"},
    ]


def test_get_timestamped_transcript_items_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_MODE", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))

    transcript_dir = tmp_path / "transcripts"
    transcript_dir.mkdir(parents=True)
    payload = {
        "results": {
            "items": [
                {"type": "pronunciation", "start_time": "1.0", "end_time": "1.5", "alternatives": [{"content": "Thoda"}]},
                {"type": "pronunciation", "start_time": "1.6", "end_time": "2.0", "alternatives": [{"content": "sa"}]},
                {"type": "pronunciation", "start_time": "6.5", "end_time": "7.2", "alternatives": [{"content": "ghee"}]},
                {"type": "punctuation", "alternatives": [{"content": "."}]},
                {"type": "pronunciation", "start_time": "8.0", "end_time": "8.6", "alternatives": [{"content": "Daalo"}]},
            ]
        }
    }
    (transcript_dir / "job2.json").write_text(json.dumps(payload), encoding="utf-8")

    segments = get_timestamped_transcript("job2")
    assert len(segments) == 2
    assert segments[0] == {"start": 1.0, "end": 7.2, "text": "Thoda sa ghee."}
    assert segments[1] == {"start": 8.0, "end": 8.6, "text": "Daalo"}


def test_extract_window_frames_local_and_clamping(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_MODE", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))

    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(parents=True)
    video_path = raw_dir / "vid1.mp4"

    # Generate a 12-second 1280x720 synthetic MP4 to verify ffmpeg scaling <= 768px and clamping.
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=orange:s=1280x720:d=12",
            "-pix_fmt",
            "yuv420p",
            str(video_path),
        ],
        capture_output=True,
        check=True,
    )

    frames_past = extract_window_frames("vid1", center_sec=5.0, direction="past")
    assert [f["timestamp_sec"] for f in frames_past] == [0.0, 1.0, 3.0, 5.0]
    for f in frames_past:
        frame_file = tmp_path / f["s3_key"]
        assert frame_file.exists()

    # Check scaled width <= 768
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(tmp_path / frames_past[0]["s3_key"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert int(probe.stdout.strip()) <= 768

    frames_wide = extract_window_frames("vid1", center_sec=6.0, direction="both", wide=True)
    # 6 + [-14, -10, -6, 6, 10, 14] clamped to [0.0, 11.5] -> [0.0, 11.5]
    assert [f["timestamp_sec"] for f in frames_wide] == [0.0, 11.5]


def test_inspect_frames_with_nova_limits_to_6_images(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_MODE", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_API_KEY", "test-key")
    monkeypatch.setenv("NOVA_MODEL_ID", "nova-2-lite-v1")

    frames_dir = tmp_path / "frames" / "j1"
    frames_dir.mkdir(parents=True)
    keys = []
    for i in range(8):
        key = f"frames/j1/t_{i}.0.jpg"
        (tmp_path / key).write_bytes(b"\xff\xd8\xff\xd9")
        keys.append(key)

    mock_response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "action_found": True,
                            "best_frame_key": "frames/j1/t_2.0.jpg",
                            "best_timestamp_sec": 2.0,
                            "estimated_quantity": "~2 tbsp",
                            "confidence": "high",
                            "visual_state": "Ghee melted in pan",
                            "reasoning": "Two tablespoons of ghee visible.",
                        }
                    )
                )
            )
        ]
    )

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = mock_response

    with patch("agent.tools.OpenAI", return_value=mock_client) as mock_openai_cls:
        result = inspect_frames_with_nova(
            frame_s3_keys=keys,
            spoken_text="thoda sa ghee",
            spoken_ts=3.0,
            question="How much ghee was added?",
        )

    mock_openai_cls.assert_called_once_with(
        api_key="test-key",
        base_url="https://api.nova.amazon.com/v1",
    )
    call_kwargs = mock_client.chat.completions.create.call_args.kwargs
    assert call_kwargs["model"] == "nova-2-lite-v1"
    content = call_kwargs["messages"][0]["content"]
    image_items = [item for item in content if item["type"] == "image_url"]
    assert len(image_items) == 6
    assert json.loads(result)["action_found"] is True


def test_orchestrator_and_qa_agent_wiring(monkeypatch):
    monkeypatch.setenv("NOVA_API_KEY", "test-key")
    sample = _sample_recipe()
    logs: list[str] = []

    mock_agent_instance = MagicMock()
    mock_agent_instance.return_value = SimpleNamespace(structured_output=sample)

    with (
        patch("agent.orchestrator.NovaAPIModel") as mock_model_cls,
        patch("agent.orchestrator.Agent", return_value=mock_agent_instance) as mock_agent_cls,
    ):
        recipe = run_andaaz_agent("demo", on_log=logs.append)

    assert recipe == sample
    assert any("Starting Andaaz Se agent" in msg for msg in logs)
    mock_model_cls.assert_called_once()
    assert mock_agent_cls.call_args.kwargs["hooks"] is not None

    # Verify hook formats tool logs properly
    hook = _ToolLogHook(logs.append)
    hook._on_before_tool_call(
        SimpleNamespace(
            tool_use={
                "name": "extract_window_frames",
                "input": {"job_id": "demo", "center_sec": 44.0, "direction": "both"},
            }
        )
    )
    assert any("Calling extract_window_frames(" in msg for msg in logs)

    qa_sample = QAResponse(
        answer="Use ~2 tbsp of ghee and sauté until the carrots turn glossy.",
        referenced_timestamp_sec=14.0,
    )
    mock_qa_agent = MagicMock()
    mock_qa_agent.return_value = SimpleNamespace(structured_output=qa_sample)

    with (
        patch("agent.qa_agent.NovaAPIModel"),
        patch("agent.qa_agent.Agent", return_value=mock_qa_agent),
    ):
        qa_res = answer_recipe_question(sample, "How much ghee?")

    assert qa_res.referenced_timestamp_sec == 14.0
