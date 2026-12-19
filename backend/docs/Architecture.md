# Architecture

Backend architecture for Andaaz Se. Companion docs: [[API]], [[Pipeline]], [[Data-Model]], [[Decisions]].

## Context

```mermaid
flowchart TB
    subgraph Browser
        UI[Next.js App Router<br/>upload / tracker / recipe / Q&A]
    end

    subgraph AWS
        API[FastAPI container<br/>ECS Express or App Runner]
        S3[(S3 bucket<br/>media, frames, transcripts, jobs)]
        TRA[Amazon Transcribe<br/>hi-IN + en-US]
        BR[Amazon Bedrock<br/>Nova Pro / Nova Lite]
        ECR[ECR image] --> API
    end

    UI -->|JSON over HTTPS| API
    UI -->|presigned PUT / GET| S3
    API -->|boto3| S3
    API -->|start + poll job| TRA
    API -->|invoke model| BR
```

The browser never holds AWS credentials. It receives short-lived presigned URLs from the backend, uploads directly to S3, and polls the backend for progress.

## Backend components

| Module | Responsibility | Owner |
| --- | --- | --- |
| `main.py` | App factory `create_app(settings)`, CORS, exception handlers, router registration; dev router mounts only when `USE_STUBS` | Yogi |
| `config.py` | Environment settings, cached singleton | Yogi |
| `core/response.py` | `ok()` / `fail()` — the only place the response envelope is built | Yogi |
| `core/errors.py` | Registered error codes and `AppError` | Yogi |
| `models/job.py` | `Stage`, `STAGE_PROGRESS`, `JobStatus`, `StageLog` | Yogi |
| `models/recipe.py` | `AndaazRecipe` and nested Pydantic models | Udi |
| `api/routes/*.py` | HTTP routes, request validation, presign refresh | Yogi |
| `services/s3_service.py` | Presigned PUT/GET, object read/write helpers | Gauru |
| `services/transcribe_service.py` | Multi-language job start, poll, segment parsing | Gauru |
| `services/ffmpeg_service.py` | Audio extraction, keyframe extraction, resize | Gauru |
| `services/job_store.py` | Read/write `recipes/{job_id}.json` (status + recipe) in S3 | Yogi |
| `services/pipeline.py` | Orchestrates the chain, writes stage logs, catches failures; stub mode simulates all stages | Yogi |
| `services/media.py` | Storage keys, presigned URL builders, local dev upload sink for stub mode | Yogi |
| `api/routes/dev.py` | Dev-only upload/media/frame stand-ins, mounted only when `USE_STUBS=true` | Yogi |
| `agent/orchestrator.py` | Strands agent: transcript + frames to `AndaazRecipe` | Udi |
| `agent/qa_agent.py` | Grounded Q&A over a completed recipe | Udi |

Each route calls at most one service or adapter function. Routes stay thin so a broken AWS call is never the reason a route cannot be demoed. Exact function signatures for every lane boundary: [[Integration-Contracts]].

## Request flow

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as FastAPI
    participant S as S3
    participant T as Transcribe
    participant N as Bedrock Nova

    B->>A: POST /api/uploads/presign
    A-->>B: { job_id, upload_url, s3_key }
    B->>S: PUT raw/{job_id}.mp4 (presigned)
    B->>A: POST /api/jobs/{job_id}/process
    A->>S: HeadObject raw/{job_id}.mp4
    A-->>B: 202 { status: TRANSCRIBING, progress: 20 }
    A->>A: BackgroundTasks -> pipeline.run
    A->>S: recipes/{job_id}.json TRANSCRIBING
    A->>T: start_transcription_job(hi-IN, en-US)
    T-->>A: transcript JSON (word timestamps)
    A->>S: transcripts/{job_id}.json + status ANALYZING_VIDEO
    A->>S: frames/{job_id}/t_{sec}.jpg
    A->>N: transcript + window frames (multimodal)
    N-->>A: AndaazRecipe JSON
    A->>S: recipe + transcript + agent logs, COMPLETED

    loop every 3s
        B->>A: GET /api/jobs/{job_id}
        A->>S: read recipes/{job_id}.json
        A-->>B: document + fresh presigned video/frame URLs
    end
```

## Runtime topology

| Concern | Choice | Notes |
| --- | --- | --- |
| Process model | Single Uvicorn process, `BackgroundTasks` | Hackathon scale; jobs are sequential per request. Documented shortcut in [[Decisions]] |
| State | S3 JSON objects | No database in a four-day build; see [[Data-Model]] |
| Media | S3 bucket, one per environment | CORS allows the frontend origin only |
| Container | `python:3.12-slim` + FFmpeg | Built by Gauru, port 8000 |
| Health | `GET /health` | Used by ECS/App Runner and by the demo |
| Region | `us-east-1` | Matches Bedrock Nova availability and the team's setup |

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `AWS_REGION` | `us-east-1` | boto3 region |
| `S3_BUCKET` | `andaaz-se-media` | Media and job artifacts |
| `BEDROCK_MODEL_ID` | `us.amazon.nova-pro-v1:0` | Vision model (us-east-1 cross-region inference profile) |
| `FRONTEND_ORIGINS` | `http://localhost:3000` | Comma-separated CORS allowlist |
| `MAX_UPLOAD_MB` | `100` | Upload cap enforced at presign |
| `PRESIGN_EXPIRES_SECONDS` | `900` | PUT/GET URL lifetime |
| `JOB_TIMEOUT_SECONDS` | `600` | Stale job guard |
| `USE_STUBS` | `true` | Serve fixtures instead of calling AWS |

Secrets never enter the repository. Local values live in `backend/.env`; the repo ships `backend/.env.example`.

## Error strategy

One envelope, one registry, one place that builds it.

- `AppError(code, message?, details?)` raised anywhere becomes a `fail()` response with the registered status code.
- `RequestValidationError` becomes `VALIDATION_FAILED` (422) with the pydantic error list in `details`.
- Unknown paths become `NOT_FOUND`, wrong methods `METHOD_NOT_ALLOWED`.
- Anything unhandled becomes `INTERNAL_ERROR` (500) and is logged server-side, with only the exception class name exposed.
- Pipeline failures never crash the request; they are written to the job document and surfaced as `stage: FAILED` with an error code the UI can explain.

Codes and payload shapes are in [[API]]. Failure paths and timeouts are in [[Pipeline]].

## Security posture

- No long-lived AWS keys in the browser or the repo; presigned URLs only.
- IAM role scoped to the single bucket and the two services used: `s3:PutObject/GetObject/ListBucket` (ListBucket lets HeadObject/GetObject return 404 instead of 403 for missing keys), `transcribe:StartTranscriptionJob/GetTranscriptionJob`, `bedrock:InvokeModel`. Owned by Gauru, reviewed once.
- Upload key is derived server-side (`raw/{job_id}.mp4|mov` from `content_type`), so a client cannot address another job's object.
- CORS restricted to the configured origins; no wildcard in production.
- Upload size capped before the presign is issued.
- No authentication in scope for the hackathon build. Recorded in [[Decisions]].

## Cost control

- 100 MB upload cap and 90–120s demo clips keep Transcribe and S3 usage trivial.
- Nova Pro used once per job, on a bounded frame set.
- Samples are pre-computed, so repeated demo runs cost nothing.
- AWS Budget alert set on the account (Gauru).
