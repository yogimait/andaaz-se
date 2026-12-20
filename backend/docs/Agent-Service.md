# AI & Agent Lane — Implementation & Verification

Documentation for the **AI & agent lane** (owner: Udi), implemented against the frozen contract in [[API]], [[Integration-Contracts]], [[Data-Model]], and [[Pipeline]], using the direct **Amazon Nova API** (`https://api.nova.amazon.com/v1`) via `strands-amazon-nova` and `openai`.

## Status

| Item | State |
| --- | --- |
| `backend/models/recipe.py` | Implemented (`AndaazRecipe`, `Ingredient`, `Checkpoint`, `RecipeStep`, `TranscriptComparison`), validates `mocks/mock_recipe.json` |
| `backend/agent/__init__.py` | Implemented — exports `run_recipe_extraction`, `RecipeResult`, `AgentModelFailed`, `AgentOutputInvalid`, `answer`, `AnswerResult`, `Citation`, `BedrockFailed` |
| `backend/agent/tools.py` | Implemented — 3 job-scoped Strands `@tool` functions with `AgentLog` trace capture |
| `backend/agent/orchestrator.py` | Implemented — `run_recipe_extraction` using `NovaAPIModel` + `Agent(..., structured_output_model=AndaazRecipe)` |
| `backend/agent/qa_agent.py` | Implemented — `answer` using `NovaAPIModel` grounded strictly in the stored `recipe` dict |
| `backend/tests/test_agent_contracts.py` | Implemented — 7 offline contract & unit tests (mocked FFmpeg, S3, and Nova calls) |
| `backend/scripts/test_agent_live.py` | Implemented — standalone live verification script against real `NOVA_API_KEY` |
| Existing backend (`pipeline.py`, routes, `job_store.py`, AWS services) | Untouched — all **43** existing tests + **7** new agent contract tests (**50 total**) pass |

---

## Architecture & Integration Flow

```mermaid
flowchart LR
    PL["services/pipeline.py<br/>_run_real(job_id)"] -->|"run_recipe_extraction(job_id, transcript, video_path)"| ORC["agent/orchestrator.py<br/>Strands Agent + NovaAPIModel"]
    ORC -->|"tool 1"| T1["get_timestamped_transcript()<br/>returns passed-in TranscriptSegment[]"]
    ORC -->|"tool 2: past / future / vague"| T2["extract_window_frames()<br/>calls services/ffmpeg_service.py"]
    T2 --> FFS["services/ffmpeg_service.py<br/>frames/{job_id}/t_{sec}.jpg"]
    ORC -->|"tool 3: max 6 frames"| T3["inspect_frames_with_nova()<br/>downloads via s3_service.download_file"]
    T3 --> S3S["services/s3_service.py"]
    T3 -->|"chat.completions.create"| NOVA["Amazon Nova API<br/>https://api.nova.amazon.com/v1"]
    ORC -->|"structured_output_model=AndaazRecipe"| NOVA

    QA_ROUTE["api/routes/qa.py<br/>POST /api/recipes/{job_id}/ask"] -->|"answer(job_id, recipe, question)"| QA["agent/qa_agent.py<br/>NovaAPIModel"]
    QA -->|"grounded AnswerResult + Citation[]"| NOVA
```

### Contract & Ownership Rules Followed
- **Zero Bedrock dependencies:** No `BedrockModel` or `bedrock-runtime` imports anywhere in `backend/agent/`. All LLM and vision calls go to `https://api.nova.amazon.com/v1`.
- **Never mutates job state or media:** The agent never reads or writes `recipes/{job_id}.json`, never downloads `raw/{job_id}.mp4`, and never deletes `video_path` (all handled by `pipeline.py` and `ffmpeg_service.py`).
- **Lazy configuration:** `NOVA_API_KEY` and `NOVA_MODEL_ID` are read via `os.getenv` at call time, never cached at import time, so test overrides (`monkeypatch.setenv`) and runtime env updates take effect cleanly.

---

## Model & Environment Configuration

Added to `backend/requirements.txt`, `backend/.env.example`, and `backend/config.py`:

- **Packages:** `strands-agents`, `strands-amazon-nova`, `openai`
- **Environment variables:**
  - `NOVA_API_KEY=` — API key for `https://api.nova.amazon.com/v1`
  - `NOVA_MODEL_ID=nova-pro-v1` — default model ID
- **Model resolution (`_resolve_nova_model_id`):**
  1. Uses `NOVA_MODEL_ID` if set.
  2. Otherwise falls back to `BEDROCK_MODEL_ID` **only** if it does not start with a Bedrock prefix (`arn:`, `us.`, `amazon.`).
  3. Defaults to `"nova-pro-v1"`.

---

## Data Schema (`backend/models/recipe.py`)

Pydantic v2 models matching [[Data-Model]] and `mocks/mock_recipe.json` field-for-field:

- `AndaazRecipe`: `recipe_title`, `cuisine_region`, `servings`, `prep_time_minutes`, `cook_time_minutes`, `ingredients`, `steps`, `raw_transcript_comparison`
- `Ingredient`: `raw_colloquial_phrase`, `standard_name`, `estimated_metric_value` (numeric `float`), `metric_unit`, `confidence_score` (`0.0`–`1.0`), `source_timestamp_seconds`, `visual_evidence_frame_key`
- `RecipeStep`: `step_number`, `title`, `instruction_text`, `start_timestamp`, `end_timestamp`, `checkpoints`
- `Checkpoint`: `timestamp_seconds`, `state_description`, `colloquial_trigger`, `frame_key`
- `TranscriptComparison`: `timestamp_seconds`, `raw_text`, `normalized_instruction`

---

## Orchestrator, Tools & Lag Alignment

### Job-Scoped Tools (`backend/agent/tools.py`)
`create_agent_tools(job_id, transcript, video_path, agent_logs)` binds the job context per run and records every tool invocation as an `AgentLog(tool=..., detail=...)` entry:

1. `get_timestamped_transcript()` — Returns the pre-transcribed `TranscriptSegment` list passed into `run_recipe_extraction`, preserving original Devanagari Hindi (`hi-IN`), Romanized Hinglish, and English phrasing.
2. `extract_window_frames(center_seconds, direction, count=6)` — Calls `services.ffmpeg_service.extract_window_frames(job_id=job_id, video_path=video_path, center_seconds=center_seconds, direction=direction, count=count)` where `direction` is strictly `"past"`, `"future"`, or `"vague"`.
3. `inspect_frames_with_nova(frame_s3_keys, question)` — Downloads up to 6 frames via `services.s3_service.download_file` into a `tempfile.TemporaryDirectory()`, base64-encodes each JPEG as `data:image/jpeg;base64,...`, and calls `openai.OpenAI(base_url="https://api.nova.amazon.com/v1").chat.completions.create(...)` to identify:
   - Exact peak-action frame key and timestamp
   - Concrete metric quantity for vague cues (`"thoda sa"`, `"itna"`, `"andaze se"`, `"चुटकी भर"`, `"थोड़ा सा"`)
   - Observable visual doneness cues (color, texture, oil separation, thickness)
   - Visual clarity (`"clear"` vs `"obscured"`)

### Lag-Alignment Strategy (`backend/agent/orchestrator.py`)
- Focuses on the **4–8** most important vague quantity and visual doneness cues to stay well within `JOB_TIMEOUT_SECONDS`.
- Classifies speech-to-action lag direction:
  - Past tense (`"daal diya"`, `"डाल दिया"`, `"ban gaya"`) → `direction="past"` (`[-8, 0]` s)
  - Future tense (`"ab daalenge"`, `"अब डालेंगे"`) → `direction="future"` (`[0, +8]` s)
  - Present / vague (`"thoda sa"`, `"dekho aisa"`, `"थोड़ा सा"`) → `direction="vague"` (`[-4, +6]` s)
- If the action is obscured in the first window, shifts/expands at most once; if still unclear, lowers `confidence_score` rather than hallucinating.

---

## Grounded Q&A Agent (`backend/agent/qa_agent.py`)

`answer(job_id: str, recipe: dict, question: str) -> AnswerResult`:
- Uses `NovaAPIModel` with structured output (`_QAAnswerModel`) converted into `AnswerResult(answer=..., citations=[Citation(timestamp_seconds, frame_key, quote)])`.
- Grounded strictly in the passed-in `recipe` dictionary; `api/routes/qa.py` signs each returned `frame_key` into a presigned `frame_url`.

---

## Error Translation

| Module | Exception | Pipeline / Route Mapping |
| --- | --- | --- |
| `agent/orchestrator.py` | `AgentModelFailed` | `BEDROCK_FAILED` (job `FAILED`) |
| `agent/orchestrator.py` | `AgentOutputInvalid` | `PIPELINE_FAILED` (job `FAILED`) |
| `agent/qa_agent.py` | `BedrockFailed` | `BEDROCK_FAILED` (HTTP 502) |

---

## Verification

### Automated Contract Tests (Offline)
Run from `backend/`:
```powershell
pytest -q
```
Verified **50 passed** (`43` existing backend tests + `7` tests in `tests/test_agent_contracts.py` covering schema validation against `mocks/mock_recipe.json`, zero Bedrock imports, exact signatures/exceptions, `_resolve_nova_model_id` fallback rules, and mocked tool-call logging).

### Manual Live Verification (Against Real `NOVA_API_KEY`)
Run from `backend/`:
```powershell
# Uses local temp directory for frame storage (no S3 required)
python scripts/test_agent_live.py --video "videos/Paneer Bhurji Shorts YouTubeShorts PaneerRecipe PaneerBhurji.mp4"

# Or use real S3 frame upload/download
python scripts/test_agent_live.py --video "videos/Paneer Bhurji Shorts YouTubeShorts PaneerRecipe PaneerBhurji.mp4" --s3
```
