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
    participant N as Bedrock Nova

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

The orchestrator (Strands, model `us.amazon.nova-pro-v1:0`) runs three tools:

| Tool | Input | Output |
| --- | --- | --- |
| `get_timestamped_transcript` | `job_id` | Segments with every vague quantity and visual checkpoint flagged |
| `extract_window_frames` | `job_id`, `center_sec`, `direction` | 5–6 JPEG keys around the cue |
| `inspect_frames_with_nova` | `frame_s3_keys`, `question` | Peak-action frame, quantity estimate, food state |

## Lag alignment

Speech rarely matches action. Direction comes from tense, then frames are inspected in that window:

| Cue type | Example | Window |
| --- | --- | --- |
| Past | "daal diya" | `[t-8, t-6, t-4, t-2, t]` |
| Future | "ab daalenge" | `[t, t+2, t+4, t+6, t+8]` |
| Vague / present | "thoda sa" | `[t-4, t-2, t, t+2, t+4, t+6]` |

If the action is not visible, the window expands once to ±14 s in 3 s steps. Still unclear: keep the closest frame and set `confidence_score` low. The UI labels that as andaaz.

Each resolved cue records `best_timestamp_sec`, a human `lag_offset` string ("Synced -4s from speech"), the quantity, the food state, and the best frame key.

## Timings (90–120 s clip)

| Step | Typical | Cap |
| --- | --- | --- |
| Transcribe start-to-complete | 30–60 s | 8 min poll |
| Video download + frame slices | 5–15 s | 120 s |
| Nova calls, 4–8 cues | 20–60 s | 180 s |
| Total | 60–140 s | `JOB_TIMEOUT_SECONDS` = 600 |

The tracker needs to feel alive from the first second; `stage_logs` and progress matter more than raw speed. Samples cover the wait in the demo.

## Failure containment

- Each stage runs inside the pipeline's `try/except`. An exception becomes `FAILED` plus `error: { code, message }`; the API keeps returning 200 with the document.
- AWS exceptions map to registered codes: Transcribe → `TRANSCRIBE_FAILED`, Bedrock → `BEDROCK_FAILED`, anything else → `PIPELINE_FAILED`.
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

`USE_STUBS=true` skips AWS and serves `mocks/`: a running document and `mock_recipe.json`. Frontend integration starts on Day 1, and the demo survives a delayed Bedrock quota. Stub output must stay contract-identical; [[Testing]] enforces it.

## Demo insurance

The two sample jobs are fully processed during prep. The demo opens a finished recipe instantly, then runs one live job if time and quota allow.
