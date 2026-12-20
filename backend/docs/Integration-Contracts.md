# Integration Contracts

Every boundary in the project, in one place. Four lanes work in parallel, so each handoff is frozen here.

- Browser to backend: [[API]] (single source, not duplicated here).
- Storage layout: [[Data-Model]].
- This page: module boundaries between the backend, the AWS services lane, the agent lane, and the frontend.

## Contract version

**Version 1.0 — 2026-12-17.** Owner: Yogi. A signature change is announced in the team channel the same day, and the caller ships the change.

## Ownership map

| Module | Owner | Called by | May write |
| --- | --- | --- | --- |
| `api/routes/*.py` | Yogi | FastAPI | nothing directly; only via `services/` |
| `services/pipeline.py` | Yogi | `BackgroundTasks` | job document via `job_store` |
| `services/job_store.py` | Yogi | routes, pipeline | `recipes/{job_id}.json` |
| `services/s3_service.py` | Gauru | routes, pipeline, agent tools | `raw/`, `frames/` binaries; presigns |
| `services/transcribe_service.py` | Gauru | pipeline | `transcripts/{job_id}.json` |
| `services/ffmpeg_service.py` | Gauru | pipeline, agent tools | `frames/{job_id}/t_{sec}.jpg` |
| `agent/orchestrator.py` | Udi | `pipeline.py` | nothing; returns data |
| `agent/tools.py` | Udi | orchestrator | frames via `ffmpeg_service`, frame bytes via `s3_service.download_file` |
| `agent/qa_agent.py` | Udi | `routes/qa.py` | nothing; returns data |

Rules that follow from the map:

1. Routes never call boto3, FFmpeg, or model APIs. One adapter call per route.
2. Agent code never writes the job document. The pipeline owns state.
3. Services never raise `AppError`; only the pipeline and routes translate errors.
4. The frontend never writes S3 except one presigned `PUT` to `raw/{job_id}.mp4|mov`.

## Storage contract

Owned by the pipeline and Gauru, consumed by everyone.

| Key | Producer | Consumer |
| --- | --- | --- |
| `raw/{job_id}.mp4` | Browser via presigned PUT | pipeline, `ffmpeg_service` |
| `transcripts/{job_id}.json` | `transcribe_service` | pipeline, orchestrator |
| `frames/{job_id}/t_{sec}.jpg` | `ffmpeg_service` | orchestrator, API signing |
| `recipes/{job_id}.json` | `job_store` | `GET /api/jobs/{id}`, qa agent |
| `recipes/sample-*.json` | Gauru, pre-baked before demo — **not yet produced** | `GET /api/samples`, `GET /api/jobs/{id}` |
| `frames/sample-*/t_{sec}.jpg` | Gauru, pre-baked; `t_8.jpg` is the card thumbnail — **not yet produced** | samples list, recipe view |
| `raw/sample-*.mp4` | Gauru, pre-baked — **not yet produced** | sample video player |

## `services/s3_service.py` — Gauru

```python
def presign_put(key: str, content_type: str, expires_in: int = 900) -> str: ...
def presign_get(key: str, expires_in: int = 900) -> str: ...
def object_exists(key: str) -> bool: ...                       # HeadObject
def upload_file(local_path: Path, key: str, content_type: str) -> str: ...
def download_file(key: str, local_path: Path) -> Path: ...
```

- Returns URLs or keys; never logs or returns credentials.
- `object_exists` returns `False` on 404, raises on other S3 errors.
- IAM needs `s3:ListBucket` on the bucket: without it S3 answers 403 instead of 404 for missing keys, and both `object_exists` and `job_store.S3Store` would mistake a normal miss for a permission error.
- JSON persistence is **not** here; `job_store` owns it.

## `services/transcribe_service.py` — Gauru

```python
def transcribe(
    job_id: str,
    media_key: str,
    media_format: str = "mp4",
    timeout_seconds: int = 480,
) -> TranscriptResult: ...

@dataclass
class TranscriptResult:
    segments: list[TranscriptSegment]   # models.job
    raw_key: str                        # transcripts/{job_id}.json
    language: str | None
```

- `IdentifyMultipleLanguages=True`, `LanguageOptions=["hi-IN", "en-US"]`.
- Polls every 5 s, caps at `timeout_seconds`, raises `TranscribeJobFailed` on `FAILED`, `TranscribeTimeout` on cap.
- Never deletes the raw Transcribe JSON; it is evidence for the demo.

## `services/ffmpeg_service.py` — Gauru

```python
def download_source(job_id: str, local_dir: Path = Path("/tmp")) -> Path: ...
def extract_window_frames(
    job_id: str,
    video_path: Path,
    center_seconds: float,
    direction: Literal["past", "future", "vague"],
    count: int = 6,
) -> list[FrameRef]: ...
def cleanup(job_id: str, local_dir: Path = Path("/tmp")) -> None: ...

@dataclass
class FrameRef:
    timestamp_seconds: float
    key: str
```

- Keys are `frames/{job_id}/t_{int(timestamp_seconds)}.jpg`; identical seconds collapse to one file.
- JPEG, longest side ≤ 768 px, `-q:v 4`.
- Direction to offsets mirrors [[Pipeline]]: past `[-8,-2]`, future `[0,+8]`, vague `[-4,+6]`.
- `cleanup` removes the temp video; must be called by the pipeline in a `finally`.

## `agent/orchestrator.py` — Udi

```python
def run_recipe_extraction(
    job_id: str,
    transcript: list[TranscriptSegment],
    video_path: Path,
) -> RecipeResult: ...

@dataclass
class RecipeResult:
    recipe: dict            # AndaazRecipe, Pydantic-validated
    agent_logs: list[AgentLog]
```

- Uses the Amazon Nova developer API (`https://api.nova.amazon.com/v1`, model `nova-pro-v1`, `NOVA_API_KEY`) through `strands-amazon-nova` + an `openai`-compatible client. Bedrock model access is disabled on the account; see [[Decisions]] #13.
- Tools are internal to the agent: `get_timestamped_transcript`, `extract_window_frames`, `inspect_frames_with_nova`; every call appends an `AgentLog`.
- Structure fixed by the schema: keys shown in [[Data-Model]]; the pipeline stores `recipe` verbatim. Frame keys are snapped to keys actually extracted by `extract_window_frames`; `estimated_metric_value > 0`; at least 2 steps.
- Raises `AgentOutputInvalid` when structured output fails after retries, `AgentModelFailed` on Nova API errors.
- Must not mutate the job document, and must finish inside the pipeline timeout.

## `agent/qa_agent.py` — Udi

```python
def answer(job_id: str, recipe: dict, question: str) -> AnswerResult: ...

@dataclass
class AnswerResult:
    answer: str
    citations: list[Citation]

@dataclass
class Citation:
    timestamp_seconds: float
    frame_key: str      # route converts to frame_url
    quote: str
```

- Grounded only in the stored recipe and its frames. No web knowledge, no invented steps.
- Calls Nova API directly with `NOVA_API_KEY`; raises `BedrockFailed` on any model error (legacy class name).
- Called by `POST /api/recipes/{job_id}/ask` only when the document is `COMPLETED`; the route wraps every exception into `BEDROCK_FAILED` 502.

## `services/pipeline.py` — Yogi

```python
def run(job_id: str) -> None
```

Order: `TRANSCRIBING` → transcribe → `ANALYZING_VIDEO` → download → agent → `complete`. Catches everything, writes `FAILED` with a registered code, and always calls `ffmpeg_service.cleanup` in `finally`. One instance per `job_id`.

## `services/job_store.py` — Yogi

```python
def create(job_id: str, s3_key: str | None = None) -> JobDocument
def get_document(job_id: str) -> JobDocument
def set_status(job_id, status: JobState, message="", error=None) -> JobDocument
def complete(job_id, recipe, raw_transcript=None, agent_logs=None) -> JobDocument
def get_recipe(job_id: str) -> dict          # raises JOB_NOT_READY
def fail_if_stale(job_id: str, timeout_seconds=None) -> JobDocument
```

Terminal documents are never rewritten. `create` is idempotent.

## Error translation

| Raised by | Exception | Becomes | HTTP |
| --- | --- | --- | --- |
| `transcribe_service` | `TranscribeJobFailed` | `TRANSCRIBE_FAILED` | 502 |
| `transcribe_service` | `TranscribeTimeout` | `JOB_TIMEOUT` | 504 |
| `orchestrator` | `AgentModelFailed` | `BEDROCK_FAILED` (legacy name; Nova API failure) | 502 |
| `orchestrator` | `AgentOutputInvalid` | `PIPELINE_FAILED` | 500 |
| `qa_agent` | `BedrockFailed` or any exception | `BEDROCK_FAILED` (legacy name; Nova API failure) | 502 |
| `ffmpeg_service` | `FFmpegFailed` | `PIPELINE_FAILED` | 500 |
| `s3_service` | `ClientError` | `INTERNAL_ERROR` (route) / `PIPELINE_FAILED` (job) | 500 |
| anything | unhandled | `INTERNAL_ERROR` | 500 |

The route layer sees one envelope; the job layer sees one document. No exception type leaks past the pipeline.

## Environment contract

| Variable | Owner | Consumers |
| --- | --- | --- |
| `AWS_REGION` | Gauru | every service |
| `S3_BUCKET` | Gauru | `s3_service`, `job_store` |
| `NOVA_API_KEY` | Udi / deploy | `orchestrator`, `qa_agent`, `tools` (direct Amazon Nova API; required in real mode) |
| `NOVA_MODEL_ID` | Udi | agent model id, default `nova-pro-v1` |
| `BEDROCK_MODEL_ID` | Udi | legacy fallback used only when not a Bedrock ARN/prefix |
| `FRONTEND_ORIGINS` | Yogi | CORS |
| `MAX_UPLOAD_MB` | Yogi | presign validation |
| `PRESIGN_EXPIRES_SECONDS` | Yogi | presign |
| `JOB_TIMEOUT_SECONDS` | Yogi | pipeline, stale guard |
| `USE_STUBS` | Yogi | entire backend |

`.env.example` is the shared list. Secrets stay local.

## Change process

1. Additive change: add the optional field or function, update this page, update mocks if the payload changed.
2. Breaking change: announce, bump the version line here, update [[API]] and the fixtures in the same PR.
3. Tests must fail when a contract regresses. A boundary without a test is a suggestion, not a contract.
