# Pipeline

How an uploaded video becomes a recipe, stage by stage, and how failures are contained. Related: [[Architecture]], [[API]], [[Data-Model]].

## State machine

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> TRANSCRIBING: POST /api/jobs/{id}/process
    TRANSCRIBING --> ANALYZING_VIDEO: transcript stored
    ANALYZING_VIDEO --> COMPLETED: AndaazRecipe validated
    QUEUED --> FAILED: stale timeout
    TRANSCRIBING --> FAILED: Transcribe job failed
    ANALYZING_VIDEO --> FAILED: agent, FFmpeg or validation error
    QUEUED --> FAILED: stale timeout
    COMPLETED --> [*]
    FAILED --> [*]
```

`COMPLETED` and `FAILED` are terminal. Progress is fixed by `STATE_PROGRESS`: QUEUED 0, TRANSCRIBING 20, ANALYZING_VIDEO 55, COMPLETED 100. A failure freezes the current value.

Frames are extracted inside `ANALYZING_VIDEO`; there is no separate frame stage.

## Sequence

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as FastAPI
    participant S as S3
    participant T as Transcribe
    participant P as pipeline
    participant G as Strands agent
    participant N as Amazon Nova API

    B->>A: POST /api/jobs/{id}/process
    A->>S: HeadObject raw/{id}.mp4
    A->>S: recipes/{id}.json status TRANSCRIBING
    A->>P: BackgroundTasks.run(job_id)
    A-->>B: 202 {status: TRANSCRIBING, progress: 20}
    P->>T: start_transcription_job(hi-IN, en-US)
    T-->>P: transcript JSON
    P->>S: transcripts/{id}.json + status ANALYZING_VIDEO
    P->>S: download video to /tmp/{id}.mp4 once
    P->>G: run(job_id, transcript, video path)
    loop every quantity or visual cue
        G->>G: classify lag direction
        G->>P: @tool extract_window_frames(center, direction)
        P->>S: frames/{id}/t_{sec}.jpg
        G->>N: inspect frames + question
        N-->>G: peak action, quantity, visual state
    end
    G-->>P: AndaazRecipe (Pydantic validated)
    P->>S: recipes/{id}.json + recipe, transcript, agent logs, COMPLETED
```

## Stage responsibilities

| State | Code | Work |
| --- | --- | --- |
| `TRANSCRIBING` | `transcribe_service` (Gauru) | Transcribe batch job, poll every 5 s, parse `audio_segments` into `[{start, end, text}]`. `media_format` is derived from the stored key extension (`mp4` / `mov`). |
| `ANALYZING_VIDEO` | `ffmpeg_service` (Gauru) | Download video once, slice 5–6 frames per cue, resize ≤ 768 px, upload to S3 |
| `ANALYZING_VIDEO` | `agent/orchestrator.py` (Udi) | Strands tool loop, lag alignment, final structured synthesis |
| both | `pipeline.py` (Yogi) | Ordering, stage logs, error translation, document writes |

## Agent tool loop

The orchestrator uses Strands Agents with the **Amazon Nova developer API** (`https://api.nova.amazon.com/v1`, model `nova-pro-v1`, `NOVA_API_KEY`). Bedrock Nova model access is disabled on the project account, so the direct Nova API is used; see [[Decisions]] #13. It runs three job-scoped tools:

| Tool | Inputs | Output |
| --- | --- | --- |
| `get_timestamped_transcript` | none (uses the job transcript) | Segments with vague quantities and visual checkpoints, recorded in `agent_logs` |
| `extract_window_frames` | `center_seconds`, `direction`, `count=6` | JPEG keys from `ffmpeg_service.extract_window_frames`, recorded in `agent_logs` |
| `inspect_frames_with_nova` | `frame_s3_keys`, `question` | Peak-action frame, positive metric estimate in `g`/`ml`, food state, confidence, reasoning |

The final structured output is validated against `AndaazRecipe` (`estimated_metric_value > 0`, `gt=0`, at least 1 ingredient, at least 2 steps). Frame keys returned by the model are snapped to keys actually extracted by `extract_window_frames` so no placeholder like `"N/A"` reaches storage.

## Lag alignment

Speech rarely matches action. Direction comes from tense, then frames are inspected in that window:

| Cue type | Example | Window |
| --- | --- | --- |
| Past | "daal diya" | `[t-8, t-6, t-4, t-2, t]` |
| Future | "ab daalenge" | `[t, t+2, t+4, t+6, t+8]` |
| Vague / present | "thoda sa" | `[t-4, t-2, t, t+2, t+4, t+6]` |

If the action is not visible, the window can be expanded once (e.g. ±10–14 s). Still unclear: keep the closest extracted frame and estimate from pan/portion with a low `confidence_score` (0.35–0.6). The UI labels low confidence as andaaz.

Each ingredient keeps `source_timestamp_seconds` and an exact `visual_evidence_frame_key`; each checkpoint keeps `timestamp_seconds` and `frame_key` returned by the frame tool. There is no separate lag-offset field in the stored recipe.

## Timings

Measured live Dec 20, 2026 on the 60 s Paneer Bhurji clip (`andaaz-se-winterhacks`):

| Step | Measured | Cap |
| --- | --- | --- |
| Transcribe start-to-complete | ~23 s | 8 min poll |
| Video download + window frames | 5–15 s | 120 s |
| Nova analysis + recipe synthesis (multi-tool loop) | 150–185 s | remaining pipeline time |
| Total pipeline (TRANSCRIBING → COMPLETED) | **191.7 s** (another run 208 s) | `JOB_TIMEOUT_SECONDS` = 600 |

The UI measured 219 s from file select to "Open Structured Recipe". One clip runs ~3–4 minutes, so an instant-demo path matters.

The tracker needs to feel alive from the first second; `stage_logs` and progress matter more than raw speed. Pre-baked samples are meant to cover the wait, but production samples are not populated yet.

## Failure containment

- Each stage runs inside the pipeline's `try/except`. An exception becomes `FAILED` plus `error: { code, message }`; the API keeps returning 200 with the document.
- AWS and model exceptions map to registered codes: Transcribe → `TRANSCRIBE_FAILED`, `TranscribeTimeout` → `JOB_TIMEOUT`, agent `AgentModelFailed` → `BEDROCK_FAILED` (legacy code name; Nova API failure), agent `AgentOutputInvalid` → `PIPELINE_FAILED`, anything else → `PIPELINE_FAILED`.
- Q&A: any exception from `qa_agent.answer` (including its `BedrockFailed`) is wrapped by the route into `AppError("BEDROCK_FAILED")` 502.
- The client never sees a stack trace, a boto3 error string, or a credential path.
- A failed job stays pollable; the UI offers "try another video", not a spinner.

## Stale-job guard

`BackgroundTasks` is in-process. A restart or redeploy mid-job orphans the run.

`GET /api/jobs/{job_id}` checks the document: if status is non-terminal and `updated_at` is older than `JOB_TIMEOUT_SECONDS`, it marks the job `FAILED` with `JOB_TIMEOUT` and returns that. The user sees a failure instead of an endless spinner. Documented shortcut; the upgrade is SQS plus a worker.

## Idempotency

`POST /api/jobs/{job_id}/process` on a job that is already running or completed returns the current document with 202. Guards double-clicks and React strict-mode double effects.

## Ordering guarantee

One pipeline per `job_id`, one writer per document. That is what makes S3 read-modify-write safe without a database. Do not parallelise stages for the same job without a lock.

## Stub mode

`USE_STUBS=true` skips AWS and the agent, and serves `mocks/`: a running document and `mock_recipe.json`. Frontend integration and offline demos work without credentials or Nova quota. Stub output must stay contract-identical; [[Testing]] enforces it.

## Demo insurance

`GET /api/samples` is built to return pre-baked sample jobs from `recipes/sample-*.json`. Stub mode seeds two fixtures; **real mode currently returns `[]` because the two production sample jobs have not been pre-baked in the bucket yet**. Until they exist, a live demo must run the ~3.5 minute pipeline on a clip, and the homepage sample card shows its empty-state message.
