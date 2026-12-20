# API Contract

The frozen REST contract for Andaaz Se. Frontend and backend both code against this document; changes are announced before they land. Related: [[Architecture]], [[Data-Model]], [[Pipeline]], [[Integration-Contracts]].

**Version 2.0 — frozen 2026-12-17.** Owner: Yogi (backend). Consumers: Shanky (frontend), Udi (agent output), Gauru (storage layout).

Base URL: `http://127.0.0.1:8000` locally, the ECS/App Runner URL in production. Interactive docs at `/docs`.

## Response envelope

Every JSON response, success or failure, uses this shape. No bare objects, no bare arrays.

```json
{ "status": true, "statusCode": 200, "data": {} }
```

```json
{
  "status": false,
  "statusCode": 404,
  "message": "Job not found.",
  "error": { "code": "JOB_NOT_FOUND", "details": { "job_id": "…" } }
}
```

- `status` is `true` only on 2xx.
- `statusCode` always equals the HTTP status.
- `data` carries the payload on success; `null` when nothing is returned.
- `error.code` comes from the registry in `core/errors.py`; `error.details` is optional.
- Clients read `status`, `message`, `data` — never a top-level field.

Two deliberate exceptions: the S3 presigned `PUT` (S3's protocol, not ours) and the OpenAPI schema at `/docs`.

## Identifiers

One id from start to finish: **`job_id`**, a UUID v4 issued by the presign endpoint.

The backend derives the storage key from it: `raw/{job_id}.mp4` (or `.mov`). The client never chooses a key and never sends one back.

## Endpoints

| # | Method | Path | Purpose |
| --- | --- | --- | --- |
| 1 | GET | `/health` | Liveness |
| 2 | POST | `/api/uploads/presign` | Issue `job_id` + S3 upload URL |
| 3 | POST | `/api/jobs/{job_id}/process` | Start the pipeline |
| 4 | GET | `/api/jobs/{job_id}` | Poll status; fetch recipe when done |
| 5 | GET | `/api/samples` | Pre-baked demo jobs |
| 6 | POST | `/api/recipes/{job_id}/ask` | Grounded Q&A |

### 1. `GET /health`

```json
{ "status": true, "statusCode": 200,
  "data": { "ok": true, "version": "0.1.0", "use_stubs": true } }
```

### 2. `POST /api/uploads/presign`

Validates the file before signing anything.

Request:

```json
{ "filename": "halwa.mp4", "content_type": "video/mp4", "size_bytes": 18874368 }
```

Rules: `content_type` in `video/mp4` or `video/quicktime`; `size_bytes` at most `MAX_UPLOAD_MB` (100).

Success (200):

```json
{ "status": true, "statusCode": 200,
  "data": {
    "job_id": "9f1c1c1e-6a9b-4b3e-9f2a-1c2d3e4f5a6b",
    "s3_key": "raw/9f1c1c1e-6a9b-4b3e-9f2a-1c2d3e4f5a6b.mp4",
    "upload_url": "https://…s3.amazonaws.com/…&X-Amz-Signature=…",
    "method": "PUT",
    "headers": { "Content-Type": "video/mp4" },
    "expires_in": 900
  } }
```

The browser performs `PUT upload_url` with exactly those headers, straight to S3. FastAPI never proxies video bytes.

Errors: `UNSUPPORTED_MEDIA_TYPE` (415), `FILE_TOO_LARGE` (413), `VALIDATION_FAILED` (422).

### 3. `POST /api/jobs/{job_id}/process`

No request body. The backend checks that `raw/{job_id}.*` exists, writes the job document, and returns immediately.

Success (202):

```json
{ "status": true, "statusCode": 202,
  "data": { "job_id": "9f1c1c1e-…", "status": "TRANSCRIBING", "progress": 20 } }
```

Idempotent: calling it again for a job already running or completed returns the current document with 202 instead of starting a second run.

Errors: `JOB_NOT_FOUND` (404) for an id that was never presigned, `MEDIA_NOT_FOUND` (404) when the object is not in the bucket.

### 4. `GET /api/jobs/{job_id}`

The polling endpoint, every 3 s. Returns the whole job document plus freshly signed media URLs. Recipe keys stored in S3 are returned as URLs on every poll, so nothing expires mid-demo.

Running:

```json
{ "status": true, "statusCode": 200,
  "data": {
    "job_id": "9f1c1c1e-…",
    "status": "ANALYZING_VIDEO",
    "progress": 55,
    "stage_logs": [
      { "status": "QUEUED", "at": "2026-12-18T10:40:55Z", "message": "Upload slot issued" },
      { "status": "TRANSCRIBING", "at": "2026-12-18T10:41:02Z", "message": "Transcribe job started (hi-IN, en-US)" },
      { "status": "ANALYZING_VIDEO", "at": "2026-12-18T10:42:34Z", "message": "Aligning 6 cues with keyframes" }
    ],
    "recipe": null,
    "raw_transcript": null,
    "agent_logs": [],
    "error": null,
    "video_url": "https://…presigned GET…",
    "created_at": "2026-12-18T10:40:55Z",
    "updated_at": "2026-12-18T10:42:34Z"
  } }
```

Completed: `status: "COMPLETED"`, `progress: 100`, `recipe` populated, `raw_transcript` and `agent_logs` filled.

How URLs are added to a completed recipe:

- top-level `video_url` — presigned GET for `raw/{job_id}.mp4`
- `recipe.ingredients[].visual_evidence_frame_url` — added next to the stored `visual_evidence_frame_key`
- `recipe.steps[].checkpoints[].frame_url` — added next to the stored `frame_key`

Keys are what S3 holds; URLs are what the browser gets. Keys never appear in `<img src>`.

Failed: `status: "FAILED"`, `error` set, `progress` frozen where it stopped.

Errors: `JOB_NOT_FOUND` (404).

### 5. `GET /api/samples`

Pre-baked demo jobs, so judges and the demo video never wait on a live pipeline.

```json
{ "status": true, "statusCode": 200,
  "data": [
    { "job_id": "sample-gajar-halwa", "title": "Gajar ka Halwa", "description": "Dadi's winter classic",
      "duration_seconds": 96, "language": "hi-IN", "thumbnail_url": "https://…", "status": "COMPLETED" },
    { "job_id": "sample-masala-chai", "title": "Masala Chai", "description": "Winter morning chai",
      "duration_seconds": 88, "language": "hi-IN", "thumbnail_url": "https://…", "status": "COMPLETED" }
  ] }
```

One-click sample flow: the UI fetches this list, then navigates straight to `/recipe/{job_id}` and polls endpoint 4 like any other job.

Stub mode seeds both entries from fixtures. Real mode returns only samples whose completed document exists in storage (`recipes/sample-*.json`), omitting missing ones; it never writes sample documents itself. Thumbnail key convention: `frames/{sample_job_id}/t_8.jpg`.

**Current state (2026-12-20):** production sample documents are not pre-baked yet, so in real mode this endpoint returns `[]`. Stub mode returns the two fixture samples.

### 6. `POST /api/recipes/{job_id}/ask`

Grounded Q&A over a completed recipe.

Request: `{ "question": "Carrots still look watery, should I add milk?" }`

```json
{ "status": true, "statusCode": 200,
  "data": {
    "answer": "At 02:10 the video shows the khoya catching at the edges; lower the flame and stir continuously.",
    "citations": [
      { "timestamp_seconds": 130.0, "frame_url": "https://…", "quote": "jab tel alag hone lage" }
    ]
  } }
```

Errors: `JOB_NOT_FOUND` (404), `JOB_NOT_READY` (409) while the job is unfinished, `BEDROCK_FAILED` (502) when the Nova model call fails. (`BEDROCK_FAILED` is the frozen code name; model calls use the direct Amazon Nova developer API, see `Decisions.md` #13.)

## Job document

Shape of `recipes/{job_id}.json`, returned verbatim inside `data` by endpoint 4 (plus URL fields).

| Field | Type | Rule |
| --- | --- | --- |
| `job_id` | string | Issued at presign, UUID v4 |
| `s3_key` | string or null | Storage key derived at presign; informational |
| `status` | enum | `QUEUED`, `TRANSCRIBING`, `ANALYZING_VIDEO`, `COMPLETED`, `FAILED` |
| `progress` | int 0–100 | Derived from status; frozen at failure |
| `stage_logs` | array | Append-only `{ status, at, message }` |
| `recipe` | object or null | `AndaazRecipe`, only after `COMPLETED` |
| `raw_transcript` | array or null | `[{ start, end, text }]` from Transcribe segments |
| `agent_logs` | array | `[{ at, tool, detail }]`, one per Strands tool call |
| `error` | object or null | `{ code, message }`, only when `FAILED` |
| `created_at` / `updated_at` | ISO 8601 UTC | `updated_at` rewritten on every write |

## Status machine

```
QUEUED 0 → TRANSCRIBING 20 → ANALYZING_VIDEO 55 → COMPLETED 100
                                             ↘ FAILED (progress frozen)
```

Frame extraction and window inspection happen inside `ANALYZING_VIDEO`; there is no separate frame stage in the contract. Exact strings, case-sensitive. Details in [[Pipeline]].

## Error codes

| Code | HTTP | Meaning |
| --- | --- | --- |
| `VALIDATION_FAILED` | 422 | Request body or params invalid |
| `UNSUPPORTED_MEDIA_TYPE` | 415 | Not MP4/MOV |
| `FILE_TOO_LARGE` | 413 | Over `MAX_UPLOAD_MB` |
| `MEDIA_NOT_FOUND` | 404 | `raw/{job_id}.*` is not in the bucket |
| `JOB_NOT_FOUND` | 404 | Unknown job id |
| `JOB_NOT_READY` | 409 | Recipe not finished yet |
| `PIPELINE_FAILED` | 500 | Unclassified pipeline failure |
| `TRANSCRIBE_FAILED` | 502 | Transcribe job failed |
| `BEDROCK_FAILED` | 502 | Nova model call failed (agent recipe or Q&A; legacy code name) |
| `JOB_TIMEOUT` | 504 | Stale job exceeded `JOB_TIMEOUT_SECONDS` |
| `NOT_FOUND` | 404 | Unknown route |
| `METHOD_NOT_ALLOWED` | 405 | Wrong HTTP method |
| `INTERNAL_ERROR` | 500 | Unhandled exception |

Codes live in `core/errors.py`. Never inline a new code string in a route.

## Contract rules

1. All JSON responses use the envelope, including errors and 404s.
2. One identifier: `job_id`, issued at presign, used by every route.
3. The client never sends an S3 key; the server derives `raw/{job_id}.mp4|mov` from `content_type`.
4. Recipe JSON stores S3 **keys** for frames, never presigned URLs. The API signs on read.
5. Polling interval is 3 s. The UI must tolerate duplicate or slightly out-of-order responses; the document is authoritative.
6. Mock fixtures (`mocks/mock_recipe.json`, `mocks/mock_job_status.json`) match this document. If a fixture and this page disagree, the page is right and the fixture is a bug.
7. Changes are additive where possible; a breaking change is announced in the team channel the same day and recorded in [[Decisions]].

## Client integration

TypeScript shapes, kept in sync with this document. `lib/api.ts` should own these and nothing else should redeclare them.

```ts
export type JobStatus =
  | "QUEUED"
  | "TRANSCRIBING"
  | "ANALYZING_VIDEO"
  | "COMPLETED"
  | "FAILED";

export type Envelope<T> =
  | { status: true; statusCode: number; data: T }
  | {
      status: false;
      statusCode: number;
      message: string;
      error: { code: string; details?: Record<string, unknown> };
    };

export interface PresignResponse {
  job_id: string;
  s3_key: string;
  upload_url: string;
  method: "PUT";
  headers: Record<string, string>;
  expires_in: number;
}

export interface Ingredient {
  raw_colloquial_phrase: string;
  standard_name: string;
  estimated_metric_value: number;
  metric_unit: string;
  confidence_score: number;
  source_timestamp_seconds: number;
  visual_evidence_frame_key: string;
  visual_evidence_frame_url?: string; // added by GET /api/jobs/{id}
}

export interface Checkpoint {
  timestamp_seconds: number;
  state_description: string;
  colloquial_trigger: string;
  frame_key: string;
  frame_url?: string; // added by GET /api/jobs/{id}
}

export interface RecipeStep {
  step_number: number;
  title: string;
  instruction_text: string;
  start_timestamp: number;
  end_timestamp: number;
  checkpoints: Checkpoint[];
}

export interface AndaazRecipe {
  recipe_title: string;
  cuisine_region: string;
  servings: number;
  prep_time_minutes: number;
  cook_time_minutes: number;
  ingredients: Ingredient[];
  steps: RecipeStep[];
  raw_transcript_comparison: {
    timestamp_seconds: number;
    raw_text: string;
    normalized_instruction: string;
  }[];
}

export interface JobDocument {
  job_id: string;
  s3_key?: string | null;
  status: JobStatus;
  progress: number;
  stage_logs: { status: JobStatus; at: string; message: string }[];
  recipe: AndaazRecipe | null;
  raw_transcript: { start: number; end: number; text: string }[] | null;
  agent_logs: { at: string; tool: string; detail: string }[];
  error: { code: string; message: string } | null;
  video_url?: string; // added by GET /api/jobs/{id}
  created_at: string;
  updated_at: string;
}

export interface SampleJob {
  job_id: string;
  title: string;
  description: string;
  duration_seconds: number;
  language: string;
  thumbnail_url: string;
  status: JobStatus;
}

export interface AskResponse {
  answer: string;
  citations: { timestamp_seconds: number; frame_url: string; quote: string }[];
}
```

Unwrap once, throw on error, never read `data` before checking `status`:

```ts
const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly statusCode: number,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  const body: Envelope<T> = await response.json();
  if (!body.status) throw new ApiError(body.error.code, body.message, body.statusCode);
  return body.data;
}
```

Upload is not wrapped in that helper: `PUT` the file to `presign.upload_url` with `presign.headers`, then call `/api/jobs/{id}/process`.

### CORS

| Origin calling | Allowlist | Methods |
| --- | --- | --- |
| Browser to FastAPI | `FRONTEND_ORIGINS` (comma-separated; default `http://localhost:3000,https://main.d28s4aktp3n7b5.amplifyapp.com` — deployed Amplify frontend included) | `GET`, `POST`, `OPTIONS`; headers `*`, `ETag` exposed |
| Browser to S3 | S3 bucket CORS (Gauru) | `PUT`, `GET`, `POST`; headers `*`, `ETag` exposed |

Both must be set before the first end-to-end test, or the upload fails with an opaque browser CORS error. `tests/test_app_config.py` pins allowed preflight for configured origins, no CORS headers for unknown origins, and hides dev routes in production boot; the live deployed URL is checked with `python scripts/smoke.py --base https://<backend-url>`.

## Mock fixtures

Frontend work starts before AWS exists. Two fixtures cover both states:

| File | State | Used by |
| --- | --- | --- |
| `mocks/mock_job_status.json` | Running, `ANALYZING_VIDEO`, 55% | Tracker component |
| `mocks/mock_recipe.json` | Recipe object embedded in a `COMPLETED` document | Recipe view, ingredient table, checkpoints |

With `USE_STUBS=true` the backend serves equivalent responses, so the UI needs no fixture loader of its own.

## Stub mode

`USE_STUBS=true` (default locally) makes the entire product runnable without AWS: a simulated pipeline advances through the real states and completes with the mock recipe, and three dev-only routes stand in for S3. They are hidden from `/docs`, never mounted when stubs are off, and are not part of the contract.

| Route | Stands in for |
| --- | --- |
| `PUT /api/dev/uploads/{job_id}` | S3 presigned PUT (raw body, stored under `backend/tmp/uploads/`) |
| `GET /api/dev/media/{job_id}` | S3 presigned GET for the video |
| `GET /api/dev/frames/{job_id}/{file}` | S3 presigned GET for a keyframe (returns a placeholder JPEG) |

`STUB_STAGE_DELAY_SECONDS` controls how slowly the simulated pipeline advances (default 1 s per step, 0 in tests). In stub mode `upload_url`, `video_url`, `frame_url` and `thumbnail_url` are absolute URLs on the backend origin (`http://127.0.0.1:8000/api/dev/...`), built from the incoming request, so the browser uses them exactly as it uses presigned S3 URLs. The `/api/dev/*` paths are server-internal.

## Examples

```bash
curl http://127.0.0.1:8000/health

curl -X POST http://127.0.0.1:8000/api/uploads/presign \
  -H "Content-Type: application/json" \
  -d "{\"filename\":\"halwa.mp4\",\"content_type\":\"video/mp4\",\"size_bytes\":18874368}"

curl -X POST http://127.0.0.1:8000/api/jobs/9f1c1c1e-6a9b-4b3e-9f2a-1c2d3e4f5a6b/process

curl http://127.0.0.1:8000/api/jobs/9f1c1c1e-6a9b-4b3e-9f2a-1c2d3e4f5a6b

curl -X POST http://127.0.0.1:8000/api/recipes/9f1c1c1e-6a9b-4b3e-9f2a-1c2d3e4f5a6b/ask \
  -H "Content-Type: application/json" \
  -d "{\"question\":\"Should I add milk now?\"}"
```

## Open questions

| # | Question | Resolution (2026-12-20) |
| --- | --- | --- |
| 1 | Accept MOV, or MP4 only? | Both accepted; key keeps `.mp4`/`.mov`; `pipeline._run_real` passes matching `media_format` to Transcribe |
| 2 | Does the frontend want `/api/samples`, or a hardcoded list? | Endpoint kept; frontend `SampleCards` calls `GET /api/samples`. Production samples are still empty (no pre-baked docs in S3) |
| 3 | Sub-progress during `ANALYZING_VIDEO`? | Not added. Flat 55% plus `stage_logs` messages, as decided |
| 4 | Q&A model? | Direct Amazon Nova API model `nova-pro-v1` via `NOVA_API_KEY` (Bedrock access disabled on the account) |

## Changelog

| Version | Date | Change |
| --- | --- | --- |
| 2.0 | 2026-12-17 | Adopted the team lead's phase flow: `job_id` at presign, `POST /api/jobs/{job_id}/process`, single `recipes/{job_id}.json` document, `frames/{job_id}/t_{sec}.jpg`, states `QUEUED`/`TRANSCRIBING`/`ANALYZING_VIDEO`/`COMPLETED`/`FAILED`. Added `MEDIA_NOT_FOUND`, client types, CORS notes, fixtures section. Removed `media_id`, `INVALID_MEDIA_KEY`, `EXTRACTING_FRAMES`. |
| 1.0 | draft | Early design draft: `POST /api/process` with `{media_id, s3_key}`, separate status and recipe documents, five stages. Superseded before the first commit. |
