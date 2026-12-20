# Andaaz Se — Documentation

Andaaz Se turns a raw Hinglish home-cooking video into a structured recipe a first-timer can follow: metric quantities, step-by-step instructions, timestamped visual checkpoints, and a side-by-side view of the raw transcript against the grounded recipe.

Built for **WeMakeDevs × AWS Builder Center — Winter Hacks**, Dec 17–20 2026, running on AWS (S3, Amazon Transcribe) with Amazon Nova (developer API) and the Strands Agents SDK. Frontend is Next.js 15; backend is FastAPI.

## The problem

Regional Indian cooking is taught in *andaaz* — instinctive estimation. "Thoda sa namak", "ek katori tel", "jab tak sunhera ho jaye". Three failures break a naive pipeline:

1. **Audio-only blindness** — colloquial quantities carry no absolute measure; the real quantity is in the hand and the vessel.
2. **Visual-only failure** — salt, sugar and hing look identical as powders without the spoken context.
3. **Audio-visual drift** — the cook narrates before or after the action, so frame *N* rarely matches sentence *N*.

The pipeline therefore pairs speech with nearby frames, then estimates quantities from vessel size and gesture.

## Docs map

| Doc | What it answers |
| --- | --- |
| [[Architecture]] | Components, request flow, deployment, configuration, error strategy |
| [[API]] | Frozen REST contract: envelope, endpoints, states, error codes |
| [[Integration-Contracts]] | Module signatures between lanes: S3, Transcribe, FFmpeg, agent, pipeline, job store |
| [[Data-Model]] | S3 layout, job document, `AndaazRecipe` schema, invariants |
| [[Pipeline]] | State machine, sequence, agent tool loop, timings, failure handling |
| [[Testing]] | Test commands, smoke matrix, live + UI verification, definition of done |
| [[Decisions]] | Why each architectural choice was made, including Nova API vs Bedrock and what was skipped |
| [[Handoff]] | Integrated status and remaining submission work |
| [[AWS-Services]] | AWS/video lane implementation notes (S3, Transcribe, FFmpeg) |
| [[Agent-Service]] | AI/agent lane implementation notes (Nova API, orchestrator, Q&A) |

## Team lanes

| Lane | Owner | Scope |
| --- | --- | --- |
| AI & agent | Udi | Pydantic recipe schema, Strands orchestrator on Nova API, lag alignment, Q&A agent |
| AWS & video | Gauru | AWS account, S3, Transcribe, FFmpeg frame extraction, deploy plan |
| Backend API & docs | Yogi | FastAPI app, routes, job state, pipeline wiring, contract, tests, documentation |
| Frontend & demo | Shanky | Next.js UI, synced video player, recipe inspector, Q&A chat, print card, demo video |

The shared integration surface is the contract in [[API]] plus its mock fixtures.

## System at a glance

```mermaid
flowchart LR
    U[Browser<br/>Next.js] -->|1 presign request| A[FastAPI backend]
    A -->|2 presigned PUT| U
    U -->|3 upload video| S[(S3 raw/)]
    U -->|4 start job| A
    A -->|5 background pipeline| P[Amazon Transcribe]
    P --> F[FFmpeg window frames]
    F --> N[Amazon Nova API<br/>Strands agent]
    N --> A
    A -->|6 poll job| Q[Browser]
```

Full detail in [[Architecture]].

## Status (2026-12-20)

| Area | State |
| --- | --- |
| Backend | All 6 contract routes, envelope, error registry, job document store, pipeline, Q&A — working |
| AWS lane | `s3_service`, `transcribe_service`, `ffmpeg_service` merged and exercised live against `andaaz-se-winterhacks` |
| Agent lane | `models/recipe.py`, `agent/orchestrator.py`, `agent/qa_agent.py`, `agent/tools.py` merged; calls Amazon Nova developer API (`nova-pro-v1`), because Bedrock model access is blocked on the account |
| Frontend | Next.js app merged; production build passes; driven in headless Chrome through upload → pipeline → recipe → Q&A |
| Tests | **50 pytest tests pass**; stub smoke 31/31; live API E2E (191.7 s job) passed; UI 16/17 checks |
| Known gap | `GET /api/samples` returns `[]` in real mode — production sample jobs not pre-baked in S3 yet (stub mode seeds 2) |
| Deploy | Frontend **deployed** on Amplify: https://main.d28s4aktp3n7b5.amplifyapp.com (HTTP 200); its origin added to backend default + `.env.example` `FRONTEND_ORIGINS` and S3 bucket CORS (local bucket). Dockerfile + `.dockerignore` + ECR workflow merged; ECS/App Runner backend service **not deployed yet** |

## Quick start

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn main:app --reload        # http://127.0.0.1:8000/docs
pytest -q                        # 50 passed
python scripts/smoke.py          # stub mode only, 31 checks

cd ..\frontend
npm ci
$env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8000"
npm run build
npm run start -- -p 3001
```

Environment variables are listed in [[Architecture]] and in `backend/.env.example`.
