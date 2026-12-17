# Andaaz Se

Turn a Hinglish home-cooking video into a structured recipe with metric quantities, timestamped steps, and visual checkpoints.

Built for **WeMakeDevs × AWS Builder Center — Winter Hacks 2026** (Dec 17–20). Runs on AWS: S3, Amazon Transcribe, Amazon Bedrock Nova, Strands Agents.

## How it works

1. Browser asks the backend for a presigned S3 URL; the backend mints `job_id` and the browser uploads straight to S3.
2. `POST /api/jobs/{job_id}/process` starts the pipeline: Amazon Transcribe (hi-IN + en-US) → FFmpeg window keyframes → Bedrock Nova Pro grounds speech against frames.
3. `GET /api/jobs/{job_id}` returns stage progress, then the finished recipe with fresh presigned video and frame URLs.

Two pre-processed sample recipes ship with the app, so the demo opens instantly.

## Layout

```
backend/    FastAPI service, backend docs, mocks
frontend/   Next.js app (separate lane, added later)
```

## Quick start (backend)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # optional; defaults boot without AWS
uvicorn main:app --reload
```

Open `http://127.0.0.1:8000/docs` for the interactive API, `GET /health` for liveness.

With `USE_STUBS=true` (the default) the whole flow runs locally with no AWS account: presign, upload to the dev sink, simulated pipeline, samples and Q&A. Set `USE_STUBS=false` once Gauru's services are wired.

```powershell
pytest -q
```

## Docs

Start at [`backend/docs/Home.md`](backend/docs/Home.md), then `backend/docs/API.md` and `backend/docs/Architecture.md`.

## AWS services used

| Service | Role |
| --- | --- |
| Amazon S3 | Video, keyframes, transcripts, job state |
| Amazon Transcribe | Code-switched Hinglish transcription with word timestamps |
| Amazon Bedrock (Nova Pro) | Multimodal grounding: transcript + frames → recipe JSON |
| ECS Express / App Runner | Container host for this API |
| Amplify Hosting | Frontend (other lane) |

## Limitations

- No authentication; demo data only.
- Jobs run in-process; a restart mid-job fails the job with a timeout message.
- Optimised for clips of 90–120 seconds, up to 100 MB.

## AI tool disclosure

This project was built with AI coding assistance. The final submission README lists every tool and the components it touched, as required by the event rules.
