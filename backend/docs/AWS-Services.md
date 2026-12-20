# AWS & Video Services — Implementation & Verification

Documentation for the **AWS & video lane** (owner: Gauru), completed on branch `gaurav-dev` against the frozen v2.0 contract in [[API]], [[Integration-Contracts]], [[Data-Model]], and [[Pipeline]].

## Status

| Item | State |
| --- | --- |
| `backend/services/s3_service.py` | Implemented, contract signatures verified, live AWS E2E passed |
| `backend/services/transcribe_service.py` | Implemented, contract signatures verified, live AWS E2E passed (27 sentence-level segments, `hi-IN` detected) |
| `backend/services/ffmpeg_service.py` | Implemented, contract signatures verified, live AWS E2E passed (vertical `720×1280` → `432×768`, clamping + cleanup verified) |
| `backend/scripts/test_aws_services.py` | Standalone real-AWS E2E verification script (outside `pytest`) |
| Existing backend (`pipeline.py`, routes, `job_store.py`) | Untouched — all **50** backend tests remain green |
| Remaining AWS-lane work | `backend/Dockerfile`, `backend/.dockerignore`, and `.github/workflows/deploy-backend-ecr.yml` are now merged (PR #3, `089c6da`) and build/push the image to ECR on `main`; still pending: ECS Express / App Runner service, prod CORS, pre-baked samples (`sample-gajar-halwa`, `sample-masala-chai`) |

---

## How the Three Services Plug Into the Backend

```mermaid
flowchart LR
    UP["api/routes/uploads.py<br/>POST /api/uploads/presign"] -->|"presign_put(key, content_type, expires_in)"| S3S["services/s3_service.py"]
    MD["services/media.py<br/>source_exists / video_url / frame_url"] -->|"object_exists(key)<br/>presign_get(key)"| S3S
    PL["services/pipeline.py<br/>_run_real(job_id)"] -->|"transcribe(job_id, s3_key, media_format)"| TRS["services/transcribe_service.py"]
    PL -->|"download_source(job_id)<br/>cleanup(job_id)"| FFS["services/ffmpeg_service.py"]
    AG["agent/orchestrator.py (Udi)<br/>extract_window_frames tool"] -->|"extract_window_frames(job_id, video_path,<br/>center_seconds, direction, count)"| FFS
    TRS -->|"get_object transcripts/{job_id}.json"| S3[(S3: andaaz-se-winterhacks)]
    FFS -->|"object_exists / download_file / upload_file"| S3S
    S3S --> S3
```

### Contract Rules Followed
- Services **never raise `AppError`**, **never log credentials**, and **never write `recipes/{job_id}.json`** (JSON persistence stays exclusively in `services/job_store.py`).
- All configuration (`AWS_REGION`, `S3_BUCKET`) is read lazily via `get_settings()`, never cached at import time, so tests and runtime overrides take effect cleanly.
- All exception class names match `services/pipeline.py`'s `ERROR_CODES` map verbatim.
- `pipeline.py` was left untouched; its two `TRANSCRIBING` stage log entries (`"Transcribe job started..."` and `"Transcript stored, N segments"`) are explicitly asserted by `tests/test_real_mode.py` and documented in [[Data-Model]].

---

## Storage Layout & Verified IAM Behavior

- **Region:** `us-east-1`
- **Bucket:** `andaaz-se-winterhacks` (set via `S3_BUCKET` in `backend/.env` and ECS env; `config.py` default remains `andaaz-se-media`)
- **Keys used by this lane:**
  - `raw/{job_id}.mp4` or `raw/{job_id}.mov` — browser presigned `PUT` target, source for Transcribe and FFmpeg
  - `transcripts/{job_id}.json` — raw Amazon Transcribe JSON (kept permanently as demo evidence)
  - `frames/{job_id}/t_{int(sec)}.jpg` — lag-aligned JPEG keyframes (≤ 768 px longest side, `-q:v 4`)
- **`s3:ListBucket` verified:** Calling `HeadObject` on a missing key (`aws s3api head-object --bucket andaaz-se-winterhacks --key raw/does-not-exist-check.mp4`) returned **`404 Not Found`** (not `403 Forbidden`), confirming both `s3_service.object_exists()` and `job_store.S3Store` handle missing objects cleanly.

---

## 1. `backend/services/s3_service.py`

### Role
Thin `boto3` S3 wrapper for presigned URLs, object existence checks, and binary file upload/download. JSON job documents are intentionally **not** handled here (`services/job_store.py` owns `recipes/{job_id}.json`).

### Exported Signatures

| Function | Caller | Behavior |
| --- | --- | --- |
| `presign_put(key: str, content_type: str, expires_in: int = 900) -> str` | `api/routes/uploads.py` | Issues short-lived presigned `PUT` URL bound to `Content-Type` |
| `presign_get(key: str, expires_in: int = 900) -> str` | `services/media.py` | Issues short-lived presigned `GET` URL for videos, frames, thumbnails, and Q&A citations |
| `object_exists(key: str) -> bool` | `services/media.py`, `ffmpeg_service.py` | Runs `HeadObject`; returns `False` on `404` / `NoSuchKey` / `NotFound` (or empty key), re-raises all other S3 errors |
| `upload_file(local_path: Path, key: str, content_type: str) -> str` | `ffmpeg_service.py` | Uploads local file with `ContentType` and returns `key` |
| `download_file(key: str, local_path: Path) -> Path` | `ffmpeg_service.py` | Creates parent directories as needed, downloads object to `local_path`, and returns `Path` |

### Key Design Details
- Forces `Config(signature_version="s3v4")` to prevent `403 SignatureDoesNotMatch` errors during direct browser `PUT` uploads in `us-east-1`.
- Never persists presigned URLs; callers always store S3 keys and re-sign on read.

---

## 2. `backend/services/transcribe_service.py`

### Role
Turns uploaded Hinglish cooking audio into tightly timestamped `TranscriptSegment` items for Udi's Strands agent while preserving the untouched raw Transcribe JSON in S3.

### Exported Signatures & Types

| Export | Mapping / Purpose |
| --- | --- |
| `transcribe(job_id: str, media_key: str, media_format: str = "mp4", timeout_seconds: int = 480) -> TranscriptResult` | Single public entrypoint called by `services/pipeline.py` |
| `TranscriptResult(segments, raw_key, language)` | `segments: list[TranscriptSegment]`, `raw_key: "transcripts/{job_id}.json"`, `language: str \| None` |
| `TranscribeJobFailed(Exception)` | Mapped by `pipeline.py` to `TRANSCRIBE_FAILED` (HTTP 502) |
| `TranscribeTimeout(Exception)` | Mapped by `pipeline.py` to `JOB_TIMEOUT` (HTTP 504) |

### Key Design Details
- Uses `IdentifyMultipleLanguages=True` and `LanguageOptions=["hi-IN", "en-US"]` for Hinglish code-switching.
- Writes directly to our bucket via `OutputBucketName=S3_BUCKET` and `OutputKey=f"transcripts/{job_id}.json"` (avoids expiring Transcribe result URLs and keeps evidence in S3).
- Names each Transcribe job `andaaz-{safe_job_id}-{epoch}` (trimmed to ≤ 200 chars, `[0-9a-zA-Z._-]+` safe) so retries on the same `job_id` never collide with `ConflictException`; the output S3 key remains `transcripts/{job_id}.json`.
- Polls every `5 s` up to `timeout_seconds`.
- **Language extraction:** prefers `results.language_codes` (highest `duration_in_seconds` — the field emitted by `IdentifyMultipleLanguages=True`), with fallback to `results.language_identification` and `results.language_code`.
- **Sentence-level segment parsing:** prefers word-level `results.items[]`, splitting on `.`, `?`, `!`, and **Hindi danda `।`** (plus soft break on `,`/`;`/`:` after 4 s and a hard cap at `8.0 s`), falling back to `results.audio_segments` only if `items` is absent.

---

## 3. `backend/services/ffmpeg_service.py`

### Role
Downloads the source video once per job, extracts lag-aligned JPEG keyframes around spoken cues, uploads them to `frames/{job_id}/t_{int(sec)}.jpg`, and guarantees local temp cleanup.

### Exported Signatures & Types

| Export | Caller / Purpose |
| --- | --- |
| `download_source(job_id: str, local_dir: Path = Path("/tmp")) -> Path` | Called by `pipeline.py`; probes `raw/{job_id}.mp4` then `raw/{job_id}.mov` via `s3_service.object_exists` (since `pipeline.py` passes only `job_id`) and downloads once |
| `extract_window_frames(job_id: str, video_path: Path, center_seconds: float, direction: Literal["past", "future", "vague"], count: int = 6) -> list[FrameRef]` | Called by Udi's `agent/orchestrator.py`; probes duration, slices clamped/deduplicated frames, uploads JPEGs, deletes each temp JPEG immediately after upload |
| `cleanup(job_id: str, local_dir: Path = Path("/tmp")) -> None` | Called in `pipeline.py`'s `finally` block; safely removes `{job_id}.mp4`, `{job_id}.mov`, and `andaaz_frames_{job_id}/` |
| `FrameRef(timestamp_seconds: float, key: str)` | Returned per uploaded keyframe |
| `FFmpegFailed(Exception)` | Mapped by `pipeline.py` to `PIPELINE_FAILED` (HTTP 500) |

### Key Design Details
- **Lag-window offsets (locked to [[Pipeline]]):**
  - `"past"`: `(-8, -6, -4, -2, 0)` (5 frames when default `count=6`)
  - `"future"`: `(0, 2, 4, 6, 8)` (5 frames when default `count=6`)
  - `"vague"`: `(-4, -2, 0, 2, 4, 6)` (6 frames when default `count=6`)
  - If a caller explicitly passes a `count` other than `6`, offsets are linearly spaced across the same direction bounds (`[-8, 0]`, `[0, +8]`, `[-4, +6]`).
- **Clamping & deduplication:** timestamps are clamped to `[0.0, max(0.0, duration - 0.1)]` and deduplicated by `int(sec)` so identical seconds collapse to one `frames/{job_id}/t_{sec}.jpg` key.
- **Fast, vertical-safe FFmpeg command:** uses input-seeking (`-ss` before `-i`), `-frames:v 1`, `-q:v 4`, and:
  ```text
  scale='min(768,iw)':'min(768,ih)':force_original_aspect_ratio=decrease
  ```
  This guarantees **longest side ≤ 768 px** for both landscape (`16:9`) and portrait (`9:16` Shorts/Reels) videos.
- **Why `local_dir: Path = Path("/tmp")` is kept as default:** matches [[Integration-Contracts]] and `tests/real_fakes.py` byte for byte. In Docker/ECS Linux containers, `/tmp` is the standard OS temp folder; on Windows local runs, `Path("/tmp")` resolves to the current drive root (e.g. `D:\tmp`), which works once created, while standalone test scripts can pass `tempfile.gettempdir()`.

---

## Real-World Bugs Caught & Fixed During Live Testing

Running our first live E2E test on a fast 60-second Hinglish YouTube Short (`Paneer Bhurji`, `720×1280`, `15.28 MB`) surfaced two real bugs in `transcribe_service.py` that would have hurt Udi's agent accuracy:

| Issue | First Live Run (Before Fix) | Second Live Run (After Fix) | Root Cause & Fix |
| --- | --- | --- | --- |
| Detected language | `Language: None` | **`Language: hi-IN`** | `IdentifyMultipleLanguages=True` writes `results.language_codes` (`language_code` + `duration_in_seconds`), not `results.language_identification` |
| Segment granularity | **`Segments (2)`** (`0.00–29.85s`, `29.86–59.72s`) | **`Segments (27)`** (crisp `1–5 s` phrases) | Fast Shorts narration had no pauses, so `audio_segments` merged 30 s chunks; parsing word-level `results.items[]` and splitting on Hindi danda `।` / `.` / `?` / `!` fixed cue alignment (e.g. *namak* moved from `14.93s` midpoint to **`[20.68s - 22.43s]`**) |

---

## Verification Summary

### 1. Offline checks (no AWS cost)
- **`pytest -q` (run from `backend/`):** **50 passed, 0 failed** (whole backend: contract, job store, routes, app config/CORS, real-mode fakes, and agent contract tests).
- **Signature parity check (`inspect.signature`):** verified every public function name, parameter name, default value, dataclass field, and exception class matches [[Integration-Contracts]] and `tests/real_fakes.py`.
- **Unit checks on pure helpers:** verified lag windowing, edge clamping, deduplication, job-name sanitization, `language_codes` extraction, and `items` sentence parsing.

### 2. Standalone live-AWS E2E test (`backend/scripts/test_aws_services.py`)
Lives under `backend/scripts/` (outside `pytest`) so `pytest -q` stays fast and offline. Uses existing `httpx` (no extra dependencies) and configures UTF-8 stdout for Devanagari output on Windows.

**Run command:**
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python scripts/test_aws_services.py
```

Optional flags: `--video <path>`, `--local-dir <path>`, `--anchor <seconds>`, `--timeout <seconds>`.

**Live results (60.00 s, `720×1280`, `16,020,580` bytes Paneer Bhurji Short in `andaaz-se-winterhacks`):**

| Step | What Was Verified | Result |
| --- | --- | --- |
| 1. Pre-flight | `.env` loaded (`us-east-1`, `andaaz-se-winterhacks`), `ffprobe` metadata | `PASS` |
| 2. Negative `object_exists` | Missing key returns `False` (not `403`) | `PASS` |
| 3. Presigned `PUT` | Direct `httpx` upload with matching `Content-Type: video/mp4` | `PASS` (`HTTP 200` + `ETag`) |
| 4. Positive `object_exists` | Uploaded video visible at `raw/{job_id}.mp4` | `PASS` |
| 5. Amazon Transcribe | `hi-IN` + `en-US` batch job, stored `transcripts/{job_id}.json`, parsed segments | `PASS` (`~19.8s`, `Language: hi-IN`, **27 segments**) |
| 6. `download_source` | Auto-resolved `.mp4` key and downloaded exact `16,020,580` bytes | `PASS` |
| 7. `extract_window_frames` + `presign_get` | Sliced `"vague"`, `"past"`, `"future"`; checked S3 existence, `ffprobe` size, and HTTPS JPEG fetch | `PASS` (Run 1 anchor `14.93s` → 9 unique frames; Run 2 anchor `0.77s` → 5 unique frames proving `t=0s` edge clamping; dimensions **`432×768`** ≤ 768 px; `presign_get` `HTTP 200 image/jpeg`) |
| 8. `cleanup` (`finally`) | Guaranteed removal of temp video and scratch dir | `PASS` |

---

## Notes on Latency & Security
- **Frame upload latency:** locally from India to `us-east-1`, each frame upload takes ~2.8–3.0 s; once deployed in ECS inside `us-east-1`, uploads will be sub-second.
- **No secrets tracked:** `.env` and `backend/videos/` are gitignored; zero access keys, secrets, or presigned URLs are committed in code or docs.

---

## Next Steps (AWS & Video Lane)
1. Commit and push `gaurav-dev`, open PR into `main` so Yogi & Udi can wire `USE_STUBS=false`.
2. Add `backend/Dockerfile` (`python:3.12-slim` + `ffmpeg`, port `8000`, health `GET /health`) and `backend/.dockerignore`.
3. Push image to Amazon ECR (`us-east-1`) and deploy via ECS Express Mode / App Runner with IAM Task Role (`s3:PutObject`, `s3:GetObject`, `s3:ListBucket`, `transcribe:StartTranscriptionJob`, `transcribe:GetTranscriptionJob`). No `bedrock:InvokeModel` is needed: model calls use the Amazon Nova developer API with `NOVA_API_KEY` (see [[Decisions]] #13).
4. Set production env vars (`USE_STUBS=false`, `S3_BUCKET=andaaz-se-winterhacks`, `AWS_REGION=us-east-1`, `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` or instance role, `NOVA_API_KEY`, `NOVA_MODEL_ID=nova-pro-v1`, `FRONTEND_ORIGINS=http://localhost:3000,https://main.d28s4aktp3n7b5.amplifyapp.com` or rely on the new default) and configure S3 bucket CORS (`http://localhost:3000`, `https://main.d28s4aktp3n7b5.amplifyapp.com`; local testing also allows `http://localhost:3001`).
5. Pre-bake `sample-gajar-halwa` and `sample-masala-chai` in S3 once Udi's agent is merged.

Related: [[Home]], [[Architecture]], [[API]], [[Integration-Contracts]], [[Data-Model]], [[Pipeline]], [[Testing]], [[Handoff]].
