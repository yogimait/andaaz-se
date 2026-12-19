# Andaaz Se — Documentation

Andaaz Se turns a raw Hinglish home-cooking video into a structured recipe a first-timer can follow: metric quantities, step-by-step instructions, timestamped visual checkpoints, and a side-by-side view of the raw transcript against the grounded recipe.

Built for **WeMakeDevs × AWS Builder Center — Winter Hacks**, Dec 17–20 2026, running on AWS (S3, Amazon Transcribe, Amazon Bedrock Nova, Strands Agents).

## The problem

Regional Indian cooking is taught in *andaaz* — instinctive estimation. "Thoda sa namak", "ek katori tel", "jab tak sunhera ho jaye". Three failures break a naive pipeline:

1. **Audio-only blindness** — colloquial quantities carry no absolute measure; the real quantity is in the hand and the vessel.
2. **Visual-only failure** — salt, sugar and hing look identical as powders without the spoken context.
3. **Audio-visual drift** — the cook narrates before or after the action, so frame *N* rarely matches sentence *N*.

The pipeline therefore has to pair speech with nearby frames, then estimate quantities from vessel size and gesture.

## Docs map

| Doc | What it answers |
| --- | --- |
| [[Architecture]] | Components, request flow, deployment, configuration, error strategy |
| [[API]] | Frozen REST contract: envelope, endpoints, stages, error codes |
| [[Integration-Contracts]] | Module signatures between lanes: S3, Transcribe, FFmpeg, agent, pipeline, job store |
| [[Handoff]] | Status and exact remaining work per lane: Gauru, Udi, Shanky, Yogi; checklists and checks |
| [[Data-Model]] | S3 layout, job status document, `AndaazRecipe` schema, invariants |
| [[Pipeline]] | Stage machine, sequence, timings, failure and timeout handling |
| [[Testing]] | Test commands, smoke matrix, definition of done |
| [[Decisions]] | Why each architectural choice was made, including what was skipped |

## Team lanes

| Lane | Owner | Scope |
| --- | --- | --- |
| AI & agent | Udi | Pydantic recipe schema, Strands orchestrator, Bedrock Nova prompts, audio-visual lag alignment, Q&A agent |
| AWS & video | Gauru | AWS account, S3, Transcribe, FFmpeg frame extraction, Docker, backend deployment |
| Backend API & docs | Yogi | FastAPI app, routes, job state, pipeline wiring, contract, tests, documentation |
| Frontend & demo | Shanky | Next.js UI, synced video player, recipe cards, Amplify hosting, demo video |

The shared integration surface is the contract in [[API]] plus its mock fixtures. Nothing merges without matching it.

## System at a glance

```mermaid
flowchart LR
    U[Browser<br/>Next.js] -->|1 presign request| A[FastAPI backend]
    A -->|2 presigned PUT| U
    U -->|3 upload video| S[(S3 raw/)]
    U -->|4 start job| A
    A -->|5 background pipeline| P[Transcribe]
    P --> F[FFmpeg frames]
    F --> N[Bedrock Nova<br/>Strands agent]
    N --> A
    A -->|6 poll job| U
```

Full detail in [[Architecture]].

## Status

| Area | State |
| --- | --- |
| Docs | Written, aligned with the team lead's five-phase flow |
| API contract | Frozen in [[API]]: 6 routes, `job_id` from presign, single job document |
| Mock fixtures | `mocks/mock_recipe.json`, `mocks/mock_job_status.json`, validated by tests |
| Backend scaffold | App boots, envelope helpers, `/health` |
| Routes | All 6 implemented and exercised in stub and real-mode fake flows; 43 tests green |
| Stub mode | Full local flow: upload sink, simulated pipeline, placeholder frames, samples, Q&A |
| Real pipeline | Branch wired to contract fakes (s3, transcribe, ffmpeg, orchestrator, qa signatures verified); awaits teammates' modules |
| AWS integration | Prod boot + CORS preflight verified locally; live bucket, creds and deploy pending Gauru |

## Quick start

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn main:app --reload
# http://127.0.0.1:8000/docs
pytest -q
```

Environment variables are listed in [[Architecture]] and in `backend/.env.example`.
