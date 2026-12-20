# Testing

Verification rules for the backend. Related: [[API]], [[Pipeline]], [[Architecture]].

## Commands

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest -q
uvicorn main:app --reload
python scripts/smoke.py        # against the running server, 31 checks
```

Run `pytest -q` before every PR. A change that breaks the envelope, the state order, the job document, or the fixtures does not merge.

## Automated checks

Six test files cover the backend (50 tests total): stub mode, contract checks, job store, app config/CORS, agent contracts (7 tests from the AI lane), and `tests/test_real_mode.py`, which exercises `USE_STUBS=false` against `tests/real_fakes.py` — fakes implementing the exact signatures from [[Integration-Contracts]] so a wiring mismatch raises `TypeError`.

| Test | Guards |
| --- | --- |
| `test_health_envelope` | Success responses carry `status`, `statusCode`, `data`; `statusCode` equals HTTP status |
| `test_unknown_route_is_enveloped` | 404 from Starlette is wrapped as `NOT_FOUND` |
| `test_job_states_are_ordered` | `STATE_PROGRESS` follows the documented state order, ends at 100, excludes `FAILED` |
| `test_create_is_idempotent` | A repeated presign cannot create two documents for one `job_id` |
| `test_status_transitions_advance_progress_and_logs` | State order, progress map, append-only logs |
| `test_failure_keeps_last_progress` | `FAILED` freezes progress and records the error code |
| `test_complete_stores_recipe_transcript_and_logs` | One write attaches recipe, transcript, agent logs, `COMPLETED`, 100 |
| `test_recipe_not_ready_before_completion` | `JOB_NOT_READY` before completion |
| `test_terminal_job_cannot_advance` | No write lands after `COMPLETED` / `FAILED` |
| `test_unknown_job_raises_contract_error` | `JOB_NOT_FOUND` 404 |
| `test_stale_job_becomes_failed` | Timeout guard turns an orphan into `JOB_TIMEOUT` |
| `test_fresh_job_is_not_stale` | The guard does not fire early |
| `test_mock_recipe_matches_contract` | Fixture keys, units, confidence range, frame-key prefix |
| `test_mock_job_status_matches_contract` | Running document parses as `JobDocument`, transcript and agent logs typed |
| `test_presign_issues_job_and_key` | Presign mints `job_id`, derives `raw/{job_id}.mp4`, returns upload tuple |
| `test_presign_rejects_bad_type` / `test_presign_rejects_oversize` | 415 and 413 before anything is signed |
| `test_process_unknown_job` / `test_process_without_upload` | 404 `JOB_NOT_FOUND` and `MEDIA_NOT_FOUND` |
| `test_full_stub_flow` | Upload, process, poll to `COMPLETED`, recipe, video and frame URLs all resolve |
| `test_process_is_idempotent` | Second `/process` returns the document, does not restart |
| `test_samples_are_seeded_and_askable` | Two samples, completed document, grounded answer with citations |
| `test_ask_before_completion` | 409 `JOB_NOT_READY` |
| `test_unknown_route_and_job_are_enveloped` | 404s keep the envelope |
| `test_real_presign_signs_with_s3_service` | Real mode signs through `presign_put(key, content_type, expires_in)` |
| `test_real_process_requires_uploaded_media` | Real `object_exists` gate before starting |
| `test_real_pipeline_runs_through_contract_modules` | Real flow calls transcribe, ffmpeg download, orchestrator with contract signatures; signs video and frame URLs; cleans temp video |
| `test_real_mov_upload_passes_matching_media_format` | `.mov` key sends `media_format="mov"` to Transcribe |
| `test_real_ask_uses_qa_agent_and_signs_citations` | Q&A route calls `qa_agent.answer`, signs citation frame keys |
| `test_real_samples_lists_only_preexisting_completed_documents` | Real mode never seeds; lists only pre-baked completed samples and signs video/thumbnail |
| `test_real_pipeline_maps_failures_to_registered_codes` | Each service exception maps to `TRANSCRIBE_FAILED` / `JOB_TIMEOUT` / `BEDROCK_FAILED` / `PIPELINE_FAILED` at frozen progress |
| `test_real_temp_video_cleaned_up_when_agent_and_ffmpeg_fail` | `cleanup` still runs after an agent failure |
| `test_real_qa_model_failure_becomes_bedrock_failed` | `/ask` model error returns 502 `BEDROCK_FAILED` with details and message |
| `test_preflight_allows_production_and_local_origins` | CORS preflight from configured origins returns allow-origin and POST in methods |
| `test_allowed_origin_receives_cors_headers_on_get` | Actual GET carries allow-origin and exposes ETag |
| `test_disallowed_origin_gets_no_cors_headers` | Unknown origin gets no CORS header; preflight rejected with 400 |
| `test_production_app_hides_dev_routes_and_exposes_contract_only` | Real boot exposes exactly the 7 contract paths; `/api/dev/*` 404 `NOT_FOUND` |
| `test_stub_app_serves_dev_frame_but_keeps_it_out_of_schema` | Stub dev routes work yet stay out of OpenAPI |
| `tests/test_agent_contracts.py` (7 tests) | `AndaazRecipe` validates `mocks/mock_recipe.json`; agent exception types; tool-call logging; Q&A structured parsing; Nova model-id resolution; asserts no Bedrock imports in `backend/agent/` |

New tests are added when logic appears: key derivation, `HeadObject` check, presign validation, route contracts. Each must fail when the behaviour regresses; no coverage theatre.

## Live verification (2026-12-20)

Run against real `andaaz-se-winterhacks`, real Transcribe, real FFmpeg and the Amazon Nova developer API with the Paneer Bhurji Shorts clip:

| Check | Result |
| --- | --- |
| `pytest -q` | 50 passed |
| Stub smoke `scripts/smoke.py` | 31/31 |
| Real API E2E (presign → S3 PUT → process → poll → ask) | PASS; pipeline COMPLETED in 191.7 s; Paneer Bhurji, 10 ingredients, 6 steps, 7 comparisons; 10/10 ingredient frame URLs and 6/6 checkpoint frame URLs; S3 video/frame GET 206 with CORS; Q&A 200 with 6 citations |
| Headless-Chrome UI E2E (production `next start`, real file input upload, tracker, recipe page, checkpoint click seek `0.0 → 8.0 s`, Metric Ingredients tab, Raw vs. Andaaz tab, Ask Dadi, reload persistence) | 16/17 checks passed; only failure = real-mode `/api/samples` empty |
| Console noise | `/favicon.ico` 404 (cosmetic); `ERR_ABORTED` on video Range requests during seek/reload (normal); no app HTTP >= 400 |

Known gap: the "Sample jobs open instantly" guarantee below is **not yet met in real mode** — no `recipes/sample-*.json` in the bucket, so `GET /api/samples` returns `[]` (stub mode returns two fixtures).

## Contract smoke matrix

Run manually against a live server with `python scripts/smoke.py` (31 checks, stdlib only, exits non-zero on failure). Every row is a demo path.

| Case | Call | Expected |
| --- | --- | --- |
| Health | `GET /health` | 200, `data.ok = true` |
| Presign good | `POST /api/uploads/presign` mp4, 18 MB | 200, `job_id` + `upload_url` |
| Presign bad type | same with `application/pdf` | 415 `UNSUPPORTED_MEDIA_TYPE` |
| Presign oversize | `size_bytes` > 100 MB | 413 `FILE_TOO_LARGE` |
| Missing field | body without `content_type` | 422 `VALIDATION_FAILED` |
| Stub upload | `PUT /api/dev/uploads/{id}` with bytes | 200 (stub mode only) |
| Process unknown id | `POST /api/jobs/nope/process` | 404 `JOB_NOT_FOUND` |
| Process before upload | valid id, object absent | 404 `MEDIA_NOT_FOUND` |
| Double process | same call twice | 202, same document, one run |
| Unknown job | `GET /api/jobs/nope` | 404 `JOB_NOT_FOUND` |
| Running poll | `GET /api/jobs/{id}` mid-pipeline | 200, non-terminal status, `recipe: null` |
| Completed poll | after pipeline | 200, `recipe` set, `video_url` and every `*_frame_url` resolve |
| Stub video | `GET /api/dev/media/{id}` | 200, bytes match the upload |
| Stub frame | `GET /api/dev/frames/{id}/t_8.jpg` | 200, `image/jpeg` |
| Samples | `GET /api/samples` | Stub mode: 2 completed entries with thumbnails; real mode currently `[]` (samples not pre-baked) |
| Ask too early | `POST /api/recipes/{id}/ask` on running job | 409 `JOB_NOT_READY` |
| Ask happy path | on completed job | 200 with `answer` + `citations` |

## Manual verification before reporting done

1. `pytest -q` green.
2. `GET /docs` renders and every route has a summary.
3. One full browser-to-AWS run: presign, upload, process, watch states, open recipe, seek a checkpoint, ask a question.
4. Error path exercised once with a deliberately broken upload (wrong content type).
5. No secret in `git status`; `.env` untracked.
6. Docs match the code: [[API]] paths and payloads, [[Pipeline]] states, [[Data-Model]] keys.
7. DevVault hub note and its `Home.md` row still describe reality.

## Definition of done for the backend

- All six routes match [[API]] byte for byte.
- Every response in the smoke matrix behaves as tabulated.
- Failed jobs are explainable in the UI, never silent.
- Sample jobs open instantly, without AWS (blocked until sample documents are pre-baked in S3).
- README setup works in under five minutes on a clean machine.

## Frontend checks

```powershell
cd frontend
npm ci
$env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8000"
npm run build
npm run start -- -p 3001
```

`npm run build` (Next 15) passes type-check + production build. For UI verification, run the backend in real mode on `:8000`, frontend on `:3001`, and drive Chrome (Playwright-core) through upload → tracker → recipe → tabs → Ask Dadi.
