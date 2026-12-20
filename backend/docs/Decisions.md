# Decisions

Architectural decisions for the Andaaz Se backend, with context and consequence. New decisions are appended; reversed decisions are marked, not deleted. Related: [[Architecture]], [[API]], [[Pipeline]], [[Testing]].

## Index

| # | Decision | Status |
| --- | --- | --- |
| 1 | One response envelope everywhere | Accepted |
| 2 | One S3 JSON document per job | Accepted |
| 3 | One identifier: `job_id` issued at presign | Accepted |
| 4 | Polling every 3 s instead of SSE | Accepted |
| 5 | `BackgroundTasks` plus a stale-job guard | Accepted, shortcut |
| 6 | Persist S3 keys, sign URLs on read | Accepted |
| 7 | `USE_STUBS` flag for the whole pipeline | Accepted |
| 8 | No auth, no `/api/v1` prefix | Accepted, event scope |
| 9 | No SSE endpoint in the first pass | Accepted |
| 10 | Small, assert-based test suite | Accepted |
| 11 | Adopt the team lead's phase flow as the contract | Accepted |
| 12 | Hardening added on top of that flow | Accepted |
| 13 | Direct Amazon Nova API instead of Amazon Bedrock | Accepted, forced by account access |

## 1. One response envelope everywhere

**Context.** Global engineering rules require `{ status, statusCode, data }` / `{ status, statusCode, message, error }`. Earlier design notes showed bare payloads.

**Decision.** `core/response.py` is the only place JSON responses are built. Errors use a registry in `core/errors.py`.

**Consequence.** Frontend unwraps `data` once in `lib/api.ts`. Agreed before Day 1.

## 2. One S3 JSON document per job

**Context.** Four days, one writer, a handful of demo jobs, no queries or transactions.

**Decision.** A single `recipes/{job_id}.json` holds status while running and the recipe, transcript and agent logs when done. No second status file.

**Consequence.** One read serves every poll, one write per transition, no cross-document consistency to maintain. Revisit if two pipelines ever share a job.

## 3. One identifier: `job_id` issued at presign

**Context.** Earlier drafts used `media_id` plus `job_id`, and the deck used `media_id`. Two identifiers invite mapping bugs.

**Decision.** The presign endpoint mints `job_id`; every key and route uses it. The client never sends a storage key back.

**Consequence.** Simpler contract, and one less way for a client to point at someone else's object.

## 4. Polling every 3 s instead of SSE

**Context.** The concept deck proposed an SSE stream; the team flow polls. Pipeline updates are seconds apart.

**Decision.** `GET /api/jobs/{job_id}` polled every 3 s, with `stage_logs` making each poll informative.

**Consequence.** No connection state to debug behind a load balancer during the demo. The document is authoritative, so duplicate polls are harmless.

## 5. `BackgroundTasks` plus a stale-job guard

**Context.** SQS plus a worker is correct at scale; it is overhead in a 72-hour build.

**Decision.** `BackgroundTasks`, with `JOB_TIMEOUT_SECONDS` turning an orphaned job into `FAILED` on the next poll.

**Consequence.** A restart mid-job loses the run and the user sees `JOB_TIMEOUT`, not an endless spinner. Upgrade path: SQS + worker.

## 6. Persist S3 keys, sign URLs on read

**Context.** Presigned URLs expire; recipes get opened days later during judging.

**Decision.** The document stores `visual_evidence_frame_key` / `frame_key`; the API adds `*_url` fields on every poll.

**Consequence.** No expired images in a demo. Signing is local computation.

## 7. `USE_STUBS` flag for the whole pipeline

**Context.** Four lanes progress in parallel, and Bedrock access can lag in a fresh account.

**Decision.** One env flag swaps AWS for the contract fixtures in `mocks/`.

**Consequence.** Frontend and API integrate on Day 1; demo survives a quota delay. Fixture drift fails tests.

## 8. No auth, no `/api/v1` prefix

**Context.** Hackathon demo, no accounts, no PII. The team lead's flow uses `/api/...`.

**Decision.** No authentication, no version prefix.

**Consequence.** Anyone with the URL can query demo data; disclosed in the README limitations. Revisit before any real deployment.

## 9. No SSE endpoint in the first pass

**Context.** Streaming looks good in a slide, but adds reconnect and buffering bugs.

**Decision.** Skipped. If the tracker feels flat after wiring, add SSE behind the same document model.

## 10. Small, assert-based test suite

**Context.** The global rule asks for one runnable check per non-trivial piece of logic.

**Decision.** `tests/test_contract.py` and `tests/test_job_store.py`, assert-based, no mocking library. `MemoryStore` injection replaces AWS.

**Consequence.** Two-second test runs, 14 checks, no fixtures to maintain. AWS calls stay in Gauru's standalone script.

## 11. Adopt the team lead's phase flow as the contract

**Context.** The lead shared a five-phase flow (presign, Transcribe, Strands alignment, persistence, UI/Q&A) that differs from the earlier playbook draft: nested process route, `job_id` from presign, single `recipes/` document, `frames/{job_id}/t_{sec}.jpg`, two active states.

**Decision.** The lead's flow wins on endpoints and storage layout. Playbook wins on lane ownership and dates. Deck wins on AWS specifics (Transcribe language options, Nova model ids, IAM scope).

**Consequence.** `docs/API.md`, `models/job.py`, `services/job_store.py`, `mocks/`, and the frontend contract all follow one shape. Renamed concepts (`media_id`, `stage`, `EXTRACTING_FRAMES`) are gone everywhere.

## 12. Hardening added on top of that flow

**Context.** The shared flow describes the happy path; judges and demos hit the edges.

**Decision.** Functional additions that do not change its structure:

| Addition | Why |
| --- | --- |
| Presign validates type and size before signing | Prevents a 200 MB ProRes upload and a silent Transcribe failure |
| `MEDIA_NOT_FOUND` check on `/process` (HeadObject) | Without it, a job whose upload failed polls until timeout |
| Idempotent `/process` | Double-click and React strict-mode double effects |
| Stale-job timeout | `BackgroundTasks` dies with the process; no endless spinner |
| `stage_logs` exposed in the document | The tracker and demo video need visible progress, not just a state |
| `agent_logs` stored and returned | The demo can show the Strands tool trace, which judges score |
| Envelope on every response | Global rule, and one unwrap in the client |
| `GET /api/samples` defined explicitly | The flow says "pre-baked sample job_id" without saying how the UI learns it |
| Explicit `JOB_NOT_READY` on Q&A | Prevents an answer generated from an unfinished recipe |
| Presigned URLs refreshed on every poll | 15-minute expiry versus a demo that runs all evening |

Rejected additions: auth, rate limiting, retry queues, multi-part upload, per-user history. No judge asks for them and each adds demo risk.

## 13. Direct Amazon Nova API instead of Amazon Bedrock

**Context.** The architecture originally named Bedrock Nova Pro (`us.amazon.nova-pro-v1:0`) with IAM `bedrock:InvokeModel`. Live probe on the project account: `bedrock-runtime converse` returns `ValidationException: Operation not allowed` for every Nova model (`amazon.nova-pro-v1:0`, `amazon.nova-lite-v1:0`, `us.amazon.nova-pro-v1:0`, `us.amazon.nova-lite-v1:0`). Account access cannot be fixed from application code.

**Decision.** The agent calls the **Amazon Nova developer API** `https://api.nova.amazon.com/v1` (`model: nova-pro-v1`) through `strands-amazon-nova`'s `NovaAPIModel` plus an `openai` client for frame inspection, authenticated by server-side `NOVA_API_KEY`. Strands Agents still drives the tool loop and `structured_output_model=AndaazRecipe`. The registered error code `BEDROCK_FAILED` (502) is kept unchanged for contract stability and now means "Nova model call failed".

**Consequence.**
- Works on today's account: the Dec 20 live run produced a complete 8-step, 9-ingredient recipe and 6-citation Q&A answer.
- AWS footprint remains S3 + Amazon Transcribe for the pipeline; `bedrock:InvokeModel` is no longer needed in IAM.
- `NOVA_API_KEY` is a new deployment secret: local `.env` only, never committed, must be set in ECS/App Runner env.
- Nova direct API caps output at 10,000 tokens per call; code asks for 8192 (recipe synthesis) and 1024 (frame inspection / Q&A).
- If Bedrock access is granted later, only `agent/orchestrator.py`, `agent/qa_agent.py`, and `agent/tools.py` need to swap the model adapter.

## Contract conflict resolution

Three sources, one contract:

| Topic | Concept deck | Playbook | Lead flow | Chosen |
| --- | --- | --- | --- | --- |
| Route prefix | `/api/v1/...` | `/api/...` | `/api/...` | Lead |
| Start job | `POST /api/v1/process/start` | `POST /api/process` | `POST /api/jobs/{job_id}/process` | Lead |
| Identifier | `media_id` | `job_id` | `job_id` from presign | Lead |
| Progress transport | SSE | polling | polling (3 s) | Lead |
| Job storage | — | `jobs/{id}/status.json` + `recipe.json` | `recipes/{job_id}.json` | Lead |
| Frame naming | `frame_0001.jpg` | FFmpeg window frames | `frames/{job_id}/t_{sec}.jpg` | Lead |
| Active states | 4 incl. frame extraction | 5 | 2 active | Lead |
| Recipe model name | `RecipeExtractionResponse` | `AndaazRecipe` | `AndaazRecipe` | Lead |
| Lane ownership | — | 4 lanes | — | Playbook |
| AWS specifics | Nova ids, IAM | Docker | — | Deck |

## Fresh-code note

The hackathon requires all commits to fall inside Dec 17–20. This repository was initialized on Dec 17, 2026 as the official project repo: every commit in its history is inside the event window. Pre-event preparation was limited to design notes and practice, which the event rules allow; no pre-event code history is carried over.
