# Data Model

Everything the backend persists lives in one S3 bucket. No database, no local state that matters. Companion docs: [[API]], [[Pipeline]], [[Architecture]].

## Bundle layout

| Key | Content | Written by |
| --- | --- | --- |
| `raw/{job_id}.mp4` | Uploaded video, original container | Browser (presigned PUT) |
| `transcripts/{job_id}.json` | Transcribe output, word timestamps kept | Pipeline |
| `frames/{job_id}/t_{sec}.jpg` | Window keyframes, ≤ 768 px longest side | Pipeline |
| `recipes/{job_id}.json` | Job document: status, then recipe + transcript + agent logs | Pipeline |

One document per job, not two. The same file is the progress record and the finished artifact, which means one read serves every poll.

Sample jobs use the same prefixes with fixed ids, `sample-gajar-halwa` and `sample-masala-chai`, intended to be pre-baked before the demo. No special `samples/` prefix. Stub mode seeds mock sample documents in memory; real mode only lists completed pre-baked documents from S3 and never fabricates them. **As of 2026-12-20 no production sample documents exist yet**, so real-mode `GET /api/samples` returns `[]`.

## Job document

Stored at `recipes/{job_id}.json`, mirroring `models/job.py`.

While running:

```json
{
  "job_id": "9f1c1c1e-6a9b-4b3e-9f2a-1c2d3e4f5a6b",
  "status": "ANALYZING_VIDEO",
  "progress": 55,
  "stage_logs": [
    { "status": "QUEUED", "at": "2026-12-18T10:40:55Z", "message": "Upload slot issued" },
    { "status": "TRANSCRIBING", "at": "2026-12-18T10:41:02Z", "message": "Transcribe job started (hi-IN, en-US)" },
    { "status": "TRANSCRIBING", "at": "2026-12-18T10:42:10Z", "message": "Transcript stored, 31 segments" },
    { "status": "ANALYZING_VIDEO", "at": "2026-12-18T10:42:34Z", "message": "Aligning 6 cues with keyframes" }
  ],
  "recipe": null,
  "raw_transcript": [
    { "start": 6.2, "end": 9.1, "text": "ab isme thoda sa namak daalenge" }
  ],
  "agent_logs": [
    { "at": "2026-12-18T10:42:40Z", "tool": "get_timestamped_transcript", "detail": "6 quantity cues, 3 visual checkpoints" }
  ],
  "error": null,
  "created_at": "2026-12-18T10:40:55Z",
  "updated_at": "2026-12-18T10:42:34Z"
}
```

When completed, `recipe` is a full `AndaazRecipe`, `raw_transcript` holds every segment, `agent_logs` holds the tool trace, `progress` is 100. Contract: [[API]].

| Field | Type | Rule |
| --- | --- | --- |
| `job_id` | string | Issued at presign; also names every S3 key |
| `status` | enum | `QUEUED`, `TRANSCRIBING`, `ANALYZING_VIDEO`, `COMPLETED`, `FAILED` |
| `progress` | int 0–100 | Derived from status, frozen at failure |
| `stage_logs` | array | Append-only `{ status, at, message }` |
| `recipe` | object or null | Set once, at completion |
| `raw_transcript` | array or null | `[{ start, end, text }]` |
| `agent_logs` | array | `[{ at, tool, detail }]` |
| `error` | object or null | `{ code, message }`, only when `FAILED` |
| `created_at` / `updated_at` | ISO 8601 UTC | `updated_at` on every write |

`JobDocument` is the single source of truth for the tracker UI. The frontend never infers progress from elapsed time.

## Recipe object

`recipe` inside the document. Frame references are **S3 keys**; the API converts them to presigned URLs at read time.

```json
{
  "recipe_title": "Gajar ka Halwa",
  "cuisine_region": "North Indian",
  "servings": 4,
  "prep_time_minutes": 15,
  "cook_time_minutes": 40,
  "ingredients": [
    {
      "raw_colloquial_phrase": "thoda sa namak",
      "standard_name": "salt",
      "estimated_metric_value": 3.5,
      "metric_unit": "g",
      "confidence_score": 0.72,
      "source_timestamp_seconds": 42.5,
      "visual_evidence_frame_key": "frames/9f1c1c1e-…/t_42.jpg"
    }
  ],
  "steps": [
    {
      "step_number": 1,
      "title": "Roast the carrots",
      "instruction_text": "Cook grated carrots on medium heat until the raw smell disappears.",
      "start_timestamp": 10.0,
      "end_timestamp": 65.0,
      "checkpoints": [
        {
          "timestamp_seconds": 58.0,
          "state_description": "carrots glossy, raw smell gone",
          "colloquial_trigger": "jab tak kacchapan chala jaye",
          "frame_key": "frames/9f1c1c1e-…/t_58.jpg"
        }
      ]
    }
  ],
  "raw_transcript_comparison": [
    {
      "timestamp_seconds": 42.0,
      "raw_text": "ab isme thoda sa namak daalenge",
      "normalized_instruction": "Add 3.5 g salt"
    }
  ]
}
```

| Block | Purpose | UI consumer |
| --- | --- | --- |
| `ingredients[]` | Colloquial phrase → metric value, with the frame that proves it | Ingredient table, evidence popover |
| `steps[]` | Ordered procedure with a playable window | Step cards, timestamp seek |
| `steps[].checkpoints[]` | "It is done when it looks like this" moments | Synced player, checkpoint badge |
| `raw_transcript_comparison[]` | Raw vs grounded toggle | Contrast view |

Fixtures: `mocks/mock_recipe.json` (a recipe object) and `mocks/mock_job_status.json` (a running document). Tests validate both against this document, so drift fails the build.

## Invariants

1. A presigned URL is never persisted. Keys are persisted; URLs are minted per response.
2. `recipes/{job_id}.json` has one writer at a time. A completed document is never rewritten.
3. `stage_logs` and `agent_logs` never lose entries.
4. Every `frame_key` starts with `frames/{job_id}/`; the API refuses to sign anything outside the job's bundle.
5. `estimated_metric_value` is a number in `metric_unit`; no strings like "a pinch" reach the API response.
6. `confidence_score` is `0.0–1.0`; the UI shows low confidence as "andaaz", never as fact.
7. `status` is one of the five documented strings. No extra states in code.

## Upload lifecycle

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as FastAPI
    participant S as S3
    B->>A: POST /api/uploads/presign {filename, content_type, size_bytes}
    A->>A: validate type + size, mint job_id
    A-->>B: job_id + PUT url (900 s)
    B->>S: PUT raw/{job_id}.mp4
    S-->>B: 200 + ETag
    B->>A: POST /api/jobs/{job_id}/process
    A->>S: HeadObject raw/{job_id}.mp4
    A->>S: write recipes/{job_id}.json status QUEUED
```

If the browser uploads but never calls `/process`, the object is orphaned. Acceptable for the hackathon; an S3 lifecycle rule on `raw/` is the future fix.

## Sizes

- Video: ≤ 100 MB, ideally 90–120 s.
- Frames: 5–6 per cue, 10–24 per job, ≤ 768 px longest side, quality 4, ~100 KB each.
- Transcript: untouched Transcribe JSON, typically 20–60 KB.
- Nothing is deleted during the event; sample jobs must stay available until judging ends.
