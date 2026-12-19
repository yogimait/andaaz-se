# Andaaz Se — Frontend

Next.js App Router frontend for **Andaaz Se** (Hinglish Video Recipe Generator), styled to match the Stitch **Hinglish Video Recipe Generator** design system and built against the frozen backend contract in [API.md](../backend/docs/API.md).

---

## What Is Done

### 1. Project & Design System Setup
- **Framework**: Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS v3.
- **Stitch Theme Tokens** ([tailwind.config.ts](./tailwind.config.ts), [globals.css](./src/app/globals.css)):
  - Colors: `#FCF9F4` surface/background, `#9B2F00` primary, `#C2410C` primary-container, `#904D00` secondary, `#FE932C` secondary-container, `#146C2E` success, `#BA1A1A` error, `#F6F3EE` / `#F0EDE9` / `#FFFFFF` surface containers, and `#E1BFB5` outline-variant.
  - Fonts ([layout.tsx](./src/app/layout.tsx)): `Space Grotesk` (display/headline), `Geist` (body/title/label), `Space Mono` (mono/timestamps), and `Material Symbols Outlined` icons.
  - Print-friendly CSS in [globals.css](./src/app/globals.css) for the **Print Card** action.

### 2. Typed Backend API Client ([src/lib/api.ts](./src/lib/api.ts))
Implements all TypeScript types (`Envelope<T>`, `JobDocument`, `AndaazRecipe`, `PresignResponse`, `SampleJob`, `AskResponse`, `HealthResponse`) and helpers matching [API.md](../backend/docs/API.md):
- `getHealth()` → `GET /health`
- `presignUpload()` → `POST /api/uploads/presign`
- `uploadFileDirect()` → direct `PUT` to `upload_url` using `XMLHttpRequest` for upload progress
- `startJobProcess()` → `POST /api/jobs/{job_id}/process`
- `getJob()` → `GET /api/jobs/{job_id}`
- `getSamples()` → `GET /api/samples`
- `askRecipe()` → `POST /api/recipes/{job_id}/ask`
- Reads `NEXT_PUBLIC_API_URL` (defaults to `http://127.0.0.1:8000` locally).

### 3. Pages & Components
- **Navigation Shell** ([src/components/AppShell.tsx](./src/components/AppShell.tsx)):
  - Left-rail navigation (`Upload & Samples`, `Recipe Studio`, `AWS Architecture`), mobile menu toggle, and live backend/job status telemetry card powered by `GET /health`.
- **Upload & Instant Samples (`/`, [src/app/page.tsx](./src/app/page.tsx))**:
  - [VideoUploader.tsx](./src/components/VideoUploader.tsx): Drag-and-drop / file picker for `.mp4` and `.mov` clips, executes presign → direct `PUT` upload with progress → process → 3s polling pipeline tracker, and links directly to `/recipe/[jobId]`.
  - [SampleCards.tsx](./src/components/SampleCards.tsx): Fetches `GET /api/samples` and renders 1-click sample cards (`thumbnail_url`, duration, language, status) linking to `/recipe/{job_id}`.
- **Recipe Studio & Synced Player (`/recipe/[jobId]`, [src/app/recipe/[jobId]/page.tsx](./src/app/recipe/%5BjobId%5D/page.tsx))**:
  - Polls `GET /api/jobs/{job_id}` every 3 seconds until `COMPLETED` or `FAILED`.
  - [PipelineTracker.tsx](./src/components/PipelineTracker.tsx): Displays `QUEUED` → `TRANSCRIBING` → `ANALYZING_VIDEO` → `COMPLETED` / `FAILED` progress and `stage_logs`.
  - [SyncedVideoPlayer.tsx](./src/components/SyncedVideoPlayer.tsx): HTML5 `<video>` player with scrubber, play/pause, `−5s`, clickable visual checkpoint thumbnails, and automatic keyframe image fallback when stub media is served.
  - [RecipeInspector.tsx](./src/components/RecipeInspector.tsx): Tabbed view with **Steps & Frames** (click-to-seek steps), **Metric Ingredients** (metric quantities, confidence badges with `< 0.7` marked as `andaaz`, evidence thumbnails, click-to-seek), and **Raw vs. Andaaz Se** (side-by-side `raw_transcript` vs. `raw_transcript_comparison` + `agent_logs`).
  - [AskDadiChat.tsx](./src/components/AskDadiChat.tsx): Grounded Q&A chat calling `POST /api/recipes/{job_id}/ask` with clickable timestamp citation pills.
  - Header includes a sample switcher (from `GET /api/samples`) and a **Print Card** button (`window.print()`).

### 4. Build Verification
- `npx tsc --noEmit` — passed with 0 errors.
- `npm run build` — passed, generating `/` and `/recipe/[jobId]`.

---

## Local Development

1. Start the backend (stub mode works without AWS):
   ```powershell
   cd backend
   .\.venv\Scripts\Activate.ps1
   uvicorn main:app --reload
   ```
2. Start the frontend:
   ```powershell
   cd frontend
   npm run dev
   ```
3. Open `http://localhost:3000`.

---

## Remaining Work
- Push `frontend/` to GitHub on `feat/frontend` and merge to `main`.
- Deploy `frontend/` to **AWS Amplify Hosting** (root directory: `frontend`) and set `NEXT_PUBLIC_API_URL` to the deployed backend HTTPS URL.
- Share the Amplify URL with backend/AWS lanes for `FRONTEND_ORIGINS` and S3 CORS.
- Run a live end-to-end test in an incognito browser and record the under-3-minute demo video.
