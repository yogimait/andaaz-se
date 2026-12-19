# Team Handoff — Status and What Each Lane Must Deliver

Written 2026-12-19. Backend is complete in stub mode and verified in real mode against contract fakes. The live demo is blocked on three lanes. This page is the checklist to unblock it.

Contract is frozen in [[API]] and [[Integration-Contracts]]. Code is on `main` at https://github.com/yogimait/andaaz-se.

## Where we stand

| Lane | Owner | State today |
| --- | --- | --- |
| Backend API | Yogi | All 6 routes live, envelope, error codes, job document, timeout guard, samples, Q&A. 43 tests pass. Stub mode runs the full browser flow without AWS |
| AWS & video | Gauru | **Nothing pushed.** No `s3_service`, `transcribe_service`, `ffmpeg_service`, `Dockerfile`, bucket, or deploy URL |
| AI & agent | Udi | **Nothing pushed.** Branch `udit` is still at `main`; no `models/recipe.py`, `agent/orchestrator.py`, `agent/qa_agent.py` |
| Frontend & demo | Shanky | **Nothing pushed.** No `frontend/` folder, no Amplify URL |

Deadline: submission Sunday 2026-12-20 by 23:59 IST. The first live end-to-end run must happen Sat Dec 19 so there is a buffer for fixes and video.

## Rules for everyone

1. Branch from `main`, never push to `main` directly: `git checkout main; git pull; git checkout -b feat/<lane>`.
2. Do not change an endpoint path, response field, S3 key, or function signature without messaging Yogi first. The contract lives in `backend/docs/API.md` and `backend/docs/Integration-Contracts.md`.
3. Never commit secrets. `.env` is local and ignored; `backend/.env.example` is the list of variables.
4. All commits must be made inside Dec 17–20. No backdated commits.
5. If your module raises an exception, use the exact class names listed below; the backend maps those names to registered error codes.

## Gauru — AWS & video lane

### Files to create

**`backend/services/s3_service.py`**

```python
def presign_put(key: str, content_type: str, expires_in: int = 900) -> str: ...
def presign_get(key: str, expires_in: int = 900) -> str: ...
def object_exists(key: str) -> bool: ...                      # HeadObject; False on 404
def upload_file(local_path: Path, key: str, content_type: str) -> str: ...
def download_file(key: str, local_path: Path) -> Path: ...
```

- boto3, region from `AWS_REGION`, bucket from `S3_BUCKET`.
- JSON persistence is already handled by `services/job_store.py`; do not duplicate it.

**`backend/services/transcribe_service.py`**

```python
def transcribe(
    job_id: str,
    media_key: str,
    media_format: str = "mp4",      # backend passes "mp4" or "mov" from key extension
    timeout_seconds: int = 480,
) -> TranscriptResult: ...

@dataclass
class TranscriptResult:
    segments: list[TranscriptSegment]   # from models.job: start, end, text
    raw_key: str                        # transcripts/{job_id}.json
    language: str | None

class TranscribeJobFailed(Exception): ...
class TranscribeTimeout(Exception): ...
```

- `IdentifyMultipleLanguages=True`, `LanguageOptions=["hi-IN", "en-US"]`, poll every 5 s, cap at `timeout_seconds`.
- Raise `TranscribeJobFailed` on FAILED and `TranscribeTimeout` on the cap. Backend maps them to `TRANSCRIBE_FAILED` 502 and `JOB_TIMEOUT` 504.

**`backend/services/ffmpeg_service.py`**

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

class FFmpegFailed(Exception): ...
```

- Keys `frames/{job_id}/t_{int(timestamp_seconds)}.jpg`; JPEG, longest side ≤ 768 px, `-q:v 4`.
- Direction offsets: past `[-8..0]`, future `[0..+8]`, vague `[-4..+6]`.
- The backend always calls `cleanup(job_id)` in a `finally`, even on failure.

**`backend/Dockerfile`** — `python:3.12-slim` + ffmpeg, installs `requirements.txt`, runs from `backend/`, port 8000, health `GET /health`.

### Infrastructure

| Item | Value |
| --- | --- |
| Region | `us-east-1` |
| S3 bucket | one bucket; CORS allows frontend origins, methods PUT/GET/POST, headers `*`, expose `ETag` |
| IAM role | `s3:PutObject/GetObject` on `bucket/*`, `s3:ListBucket` on `bucket` (required so missing keys return 404, not 403), `transcribe:StartTranscriptionJob/GetTranscriptionJob`, `bedrock:InvokeModel` on `amazon.nova-*` |
| Deploy | ECS Express or App Runner; public HTTPS URL |
| Env in deploy | `USE_STUBS=false`, `S3_BUCKET`, `AWS_REGION=us-east-1`, `FRONTEND_ORIGINS=<amplify-url>`, keep other defaults |

### Pre-baked sample jobs (needed for instant demo)

For each id in `sample-gajar-halwa`, `sample-masala-chai`:

| Key | Content |
| --- | --- |
| `raw/{id}.mp4` | The filmed sample video |
| `frames/{id}/t_{sec}.jpg` | Keyframes used by the recipe; `t_8.jpg` is the card thumbnail |
| `recipes/{id}.json` | Completed `JobDocument`: `job_id`, `s3_key: raw/{id}.mp4`, `status: "COMPLETED"`, `progress: 100`, `stage_logs`, `recipe` (real `AndaazRecipe`), `raw_transcript`, `agent_logs`, `error: null`, timestamps |

Shapes: [[Data-Model]]. Real mode only lists samples whose completed document exists; it omits missing ones.

### Check

```powershell
cd backend
$env:USE_STUBS="false"; $env:S3_BUCKET="<your-bucket>"
uvicorn main:app --port 8000
# then: POST /api/uploads/presign -> PUT file to upload_url -> POST /api/jobs/{id}/process -> poll GET /api/jobs/{id}
```

Report to Yogi: bucket name, region, deploy URL, and whether `boto3` credentials are available locally for a real test.

## Udi — AI & agent lane

### Files to create

**`backend/models/recipe.py`** — Pydantic models matching [[Data-Model]] and `backend/mocks/mock_recipe.json`: `IngredientMapping`, `VisualCheckpoint`, `RecipeStep`, `AndaazRecipe` (`recipe_title`, `cuisine_region`, `servings`, `prep_time_minutes`, `cook_time_minutes`, `ingredients`, `steps`, `raw_transcript_comparison`).

**`backend/agent/__init__.py`** — make `agent` a package.

**`backend/agent/orchestrator.py`**

```python
def run_recipe_extraction(
    job_id: str,
    transcript: list[TranscriptSegment],   # models.job
    video_path: Path,
) -> RecipeResult: ...

@dataclass
class RecipeResult:
    recipe: dict          # AndaazRecipe, validated
    agent_logs: list[AgentLog]   # models.job: at, tool, detail

class AgentModelFailed(Exception): ...
class AgentOutputInvalid(Exception): ...
```

- Tools: `get_timestamped_transcript`, `extract_window_frames`, `inspect_frames_with_nova`.
- Frame keys must start with `frames/{job_id}/`; the API refuses to sign anything else.
- Recipe must include `raw_transcript_comparison`.
- Raise only the two classes above so the backend maps them to `BEDROCK_FAILED` and `PIPELINE_FAILED`.
- Must not write the job document itself; pipeline does that after you return.

**`backend/agent/qa_agent.py`**

```python
def answer(job_id: str, recipe: dict, question: str) -> AnswerResult: ...

@dataclass
class AnswerResult:
    answer: str
    citations: list[Citation]

@dataclass
class Citation:
    timestamp_seconds: float
    frame_key: str      # frames/{job_id}/t_{sec}.jpg
    quote: str
```

- Grounded in the stored recipe and its frames only. Any exception raised here becomes `BEDROCK_FAILED` 502 in the envelope; the class name appears in `error.details.error`.

### Check

```powershell
cd backend
pytest -q
# standalone: feed mocks/mock_recipe.json + mock segments through run_recipe_extraction and validate against AndaazRecipe
```

`tests/real_fakes.py` shows the exact shapes and exception names the backend expects. Your real modules replace the fakes when `USE_STUBS=false`.

Report to Yogi: any field you could not produce from Nova, and whether Bedrock Nova access is live on the account.

## Shanky — frontend & demo lane

### Deliverables

| Item | Detail |
| --- | --- |
| `frontend/` Next.js app | Built against `backend/docs/API.md` (TS types and `api<T>()` helper are in the doc) |
| `NEXT_PUBLIC_API_URL` | `http://127.0.0.1:8000` locally, deployed backend URL in prod |
| Amplify URL | Send to Yogi for `FRONTEND_ORIGINS` and S3 bucket CORS |
| Demo video | Under 3 minutes; show live pipeline states, sample recipe, Raw vs Andaaz toggle, Q&A; include AWS console traces if Gauru's deploy is live |
| Mismatch reports | If a payload differs from the doc, message Yogi before changing the client; mocks and doc are the source of truth |

### How to run against the backend today, no AWS

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn main:app --reload          # stub mode default, full flow works with fake media
```

Samples: `GET /api/samples` returns two completed jobs; clicking one navigates to `/recipe/{job_id}` and polls `GET /api/jobs/{job_id}`. Upload flow: presign, PUT bytes to `upload_url`, `POST /api/jobs/{id}/process`, poll every 3 s.

## Yogi — backend lane remaining

| Item | Status |
| --- | --- |
| Live AWS run, real smoke matrix, prod CORS check on HTTPS URL | Waiting on Gauru deploy + env values |
| `scripts/check_integration.py` signature check for teammate modules | Optional, add when their files land |
| Final `README.md` and submission write-up | Ready to write now |
| Docs sync after deploy | After live URL exists |

## Integration order (Dec 19)

1. Gauru pushes services + bucket + deploy URL; Udi pushes models + agent; both keep modules importable from `backend/`.
2. Yogi boots `uvicorn main:app` with `USE_STUBS=false` in `backend/` and runs the flow manually.
3. Run `scripts/smoke.py --base <live-url>` once the URL is HTTPS.
4. Shanky points `NEXT_PUBLIC_API_URL` at the live URL, verifies in an incognito browser.
5. Record demo video, fill README AI disclosure list, submit before midnight Dec 20 IST.

Questions or blockers: message Yogi. Do not work around the contract silently.

Related: [[Home]], [[API]], [[Integration-Contracts]], [[Data-Model]], [[Testing]]
