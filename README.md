# Andaaz Se

Turn a Hinglish home-cooking video into a structured recipe with metric quantities, timestamped steps, and visual checkpoints.

Built for **WeMakeDevs × AWS Builder Center — Winter Hacks 2026** (Dec 17–20). Runs on AWS: Amazon S3, Amazon Transcribe, Amazon Nova (Nova developer API), Strands Agents; FastAPI backend and Next.js frontend.

## How it works

1. Browser asks the backend for a presigned S3 URL; the backend mints `job_id` and the browser uploads straight to S3.
2. `POST /api/jobs/{job_id}/process` starts the pipeline: Amazon Transcribe (hi-IN + en-US) → FFmpeg window keyframes → Strands Agent + Amazon Nova (`nova-pro-v1`) grounds speech against frames.
3. `GET /api/jobs/{job_id}` returns status progress, then the finished recipe with fresh presigned video and frame URLs.
4. `/recipe/{job_id}` shows the synced player, Hinglish-to-metric ingredient table, step checkpoints, raw-vs-grounded transcript, and "Ask Dadi's Video" Q&A.

Samples: `GET /api/samples` serves pre-baked demo jobs. Stub mode seeds two from fixtures; production samples are **not pre-baked yet**, so real mode currently returns an empty list.

## Layout

```
backend/    FastAPI service, services (S3/Transcribe/FFmpeg), agent, docs, mocks, tests
frontend/   Next.js 15 app (upload, recipe studio, Q&A, print card)
```

## Quick start (backend)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # fill AWS + NOVA_API_KEY values
uvicorn main:app --reload        # http://127.0.0.1:8000/docs
```

`.env` keys: `AWS_REGION`, `S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `NOVA_API_KEY`, `NOVA_MODEL_ID=nova-pro-v1`, `FRONTEND_ORIGINS`. `USE_STUBS=true` (default in `.env.example`) runs a full offline flow with simulated pipeline, dev upload sink and sample fixtures; set `USE_STUBS=false` for the real AWS/Nova pipeline.

## Quick start (frontend)

```powershell
cd frontend
npm ci
$env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8000"
npm run build
npm run start -- -p 3001         # or `npm run dev`
```

Frontend origin must be in backend `FRONTEND_ORIGINS` and in the S3 bucket CORS `AllowedOrigins`.

## Tests

```powershell
cd backend
pytest -q                        # 50 tests
python scripts/smoke.py          # 31 checks against a running server (stub mode)
```

Verified live on Dec 20, 2026: real S3 upload → Transcribe → FFmpeg → Nova → recipe in 191.7 s; all ingredient/checkpoint frame URLs signed and fetching (HTTP 206); Q&A with citations; headless Chrome UI flow passed 16/17 checks (only failure: real-mode samples empty).

## Docs

Start at [`backend/docs/Home.md`](backend/docs/Home.md), then `backend/docs/API.md`, `backend/docs/Architecture.md`, `backend/docs/Handoff.md`.

## Services used

| Service | Role |
| --- | --- |
| Amazon S3 | Video, keyframes, transcripts, job documents |
| Amazon Transcribe | Code-switched Hinglish transcription (hi-IN + en-US) |
| Amazon Nova (developer API, `nova-pro-v1`) | Multimodal grounding: transcript + frames → recipe JSON; Q&A. Direct Nova API is used because Amazon Bedrock model access is disabled on the project account (`Operation not allowed` for all Nova models); backend calls use `NOVA_API_KEY` |
| Strands Agents SDK | Tool loop (`get_timestamped_transcript`, `extract_window_frames`, `inspect_frames_with_nova`) |
| ECS Express / App Runner | Backend container host — Dockerfile + ECR workflow merged, **service/URL not deployed yet** |
| AWS Amplify Hosting | Frontend host — **not deployed yet** (GitHub App authorization pending) |

## Limitations

- No authentication; demo data only.
- Jobs run in-process (`BackgroundTasks`); a restart mid-job fails the job on next poll with `JOB_TIMEOUT`.
- Optimised for clips of 60–120 seconds, up to 100 MB. A live run takes ~3–4 minutes; pre-baked samples are the intended instant demo path.
- Samples are not yet pre-baked in the production bucket, so `/api/samples` returns `[]` in real mode.
- No AWS deployment yet; tested locally against the real `andaaz-se-winterhacks` bucket.

## AI tool disclosure

This project was built with AI coding assistance. The final submission README must list every tool and the components it touched, as required by the event rules (placeholder — fill before submitting).
