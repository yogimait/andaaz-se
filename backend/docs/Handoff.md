# Team Handoff — Integrated Status

Updated 2026-12-20. All four lanes are merged on `main` (https://github.com/yogimait/andaaz-se). This page replaces the Dec 19 "what to deliver" checklist with what actually landed, what was verified live, and the short list that remains before submission.

## Lanes — merged state

| Lane | Owner | State on `main` |
| --- | --- | --- |
| Backend API & docs | Yogi | 6 routes, envelope, error registry, job document store, pipeline, Q&A, 43 tests; plus backend docs and fix commits |
| AWS & video | Gauru | `services/s3_service.py`, `transcribe_service.py`, `ffmpeg_service.py`, `docs/AWS-Services.md`, `scripts/test_aws_services.py` (PR #1 merged); `backend/Dockerfile`, `backend/.dockerignore`, `.github/workflows/deploy-backend-ecr.yml` (PR #3 merged `089c6da`) |
| AI & agent | Udi | `models/recipe.py`, `agent/{orchestrator,qa_agent,tools}.py`, `docs/Agent-Service.md`, `scripts/test_full_flow.py`, `tests/test_agent_contracts.py` (PR #2 merged; duplicate `Nova-service/` and test artifacts removed in cleanup `793d138`, then video/artifacts kept local/gitignored) |
| Frontend & demo | Shanky | `frontend/` Next.js 15 app: upload + live tracker, samples, recipe studio, synced video player, ingredient table, raw-vs-grounded tab, Ask Dadi chat, print CSS (merged `27e6347`). **Deployed on AWS Amplify: https://main.d28s4aktp3n7b5.amplifyapp.com** (HTTP 200 verified Dec 20) |

Total tests: **50 passed** (`pytest -q` from `backend/`).

## Model provider — Amazon Nova developer API (not Bedrock)

Tested live on the project account: every Amazon Bedrock Nova model (`amazon.nova-pro-v1:0`, `amazon.nova-lite-v1:0`, both `us.` inference profiles) returns `ValidationException: Operation not allowed`. Access cannot be enabled from app code.

The agent therefore calls the **Amazon Nova developer API** at `https://api.nova.amazon.com/v1` (model `nova-pro-v1`) through `strands-amazon-nova`'s `NovaAPIModel` and an `openai` client, authenticated by `NOVA_API_KEY`. Strands Agents still runs the tool loop and validates `AndaazRecipe`. The error code `BEDROCK_FAILED` (502) is kept as a legacy name and now means "Nova model call failed". Full rationale: [[Decisions]] #13.

- `NOVA_API_KEY` lives only in local `backend/.env` / deployment env. Never commit it.
- Nova direct API output cap: 10,000 tokens per call; code requests 8192 (recipe synthesis) and 1024 (frame inspection and Q&A).
- IAM no longer needs `bedrock:InvokeModel`; keep `s3:PutObject/GetObject/ListBucket` and `transcribe:StartTranscriptionJob/GetTranscriptionJob`.

## Verified live (Dec 20, 2026)

Bucket `andaaz-se-winterhacks`, real Transcribe, real FFmpeg, real Nova API, Paneer Bhurji Shorts clip:

| Test | Result |
| --- | --- |
| `pytest -q` | 50 passed |
| Stub smoke `scripts/smoke.py` | 31/31 |
| Real API E2E: presign → S3 PUT → process → poll → ask | PASS — COMPLETED in 191.7 s; Paneer Bhurji, 10 ingredients, 6 steps, 7 comparisons; 10/10 ingredient frame URLs, 6/6 checkpoint frame URLs; video/frame GET 206 + CORS; Q&A 200, 6 citations |
| Headless Chrome UI E2E on production `next start` | 16/17 PASS — file-input upload, live tracker (`TRANSCRIBING` → `ANALYZING_VIDEO` → `COMPLETED`), Open Structured Recipe, video plays signed URL (59.7 s), checkpoint click seeks `0.0 → 8.0 s`, Metric Ingredients table, Raw vs. Andaaz Se + tool trace, Ask Dadi answer + citation, reload persistence |
| UI failure | Real-mode `/api/samples` returns `[]`, so the homepage "Instant 1-click demos" card shows "No pre-baked samples available yet" |

## What remains before submission

| Priority | Item | Owner |
| --- | --- | --- |
| P0 | Pre-bake the two sample jobs in S3 (`recipes/sample-*.json`, `raw/sample-*.mp4`, `frames/sample-*/t_*.jpg`) so real-mode `/api/samples` returns entries and the demo has an instant path | Gauru + Yogi |
| P0 | Deploy backend service (ECS Express / App Runner from the ECR image built by `.github/workflows/deploy-backend-ecr.yml`; env `USE_STUBS=false`, bucket vars, `NOVA_API_KEY` in deployment env, `FRONTEND_ORIGINS=http://localhost:3000,https://main.d28s4aktp3n7b5.amplifyapp.com` or default) | Gauru |
| P1 | Production CORS already prepared: backend default + `.env.example` include the Amplify origin; local bucket CORS includes it. After backend deploy, set `NEXT_PUBLIC_API_URL` to the deployed backend URL and rebuild/redeploy Amplify frontend | Gauru + Shanky |
| P0 | Record the under-3-minute demo video (live pipeline stages + recipe studio + Q&A; show AWS console traces for S3/Transcribe) and submit the form | Shanky + team |
| P1 | Fill the README "AI tool disclosure" list (every tool and component touched) | Team |
| P1 | Amplify GitHub authorization: repo is on a personal account so API cannot grant Admin to `Shankar-0707`; owner must authorize the Amplify GitHub App / add webhook or move repo to an org | Yogi (owner) |
| P2 | Missing `/favicon.ico` (404 in browser console); UI copy says "Bedrock Nova Pro Grounded" while runtime uses Nova API; remove/relocate committed `full_flow_output.json` test artifact; pin `strands-agents`, `strands-amazon-nova`, `openai` versions in `requirements.txt` | Shanky / Yogi |

## Working commands

```powershell
# backend
cd backend
.\.venv\Scripts\Activate.ps1
$env:USE_STUBS="false"           # real mode needs .env AWS + NOVA_API_KEY
uvicorn main:app --port 8000
pytest -q                        # 50 tests
python scripts/smoke.py          # stub mode only, 31 checks

# frontend
cd frontend
npm ci
$env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8000"
npm run build
npm run start -- -p 3001         # port 3000 may be taken by another local project
```

Live API flow script: `python scripts/test_full_flow.py --base-url http://127.0.0.1:8000 --video "videos/<clip>.mp4"`.

Related: [[Home]], [[API]], [[Integration-Contracts]], [[Data-Model]], [[Pipeline]], [[Testing]], [[Decisions]]
