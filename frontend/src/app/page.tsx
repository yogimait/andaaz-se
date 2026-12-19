import { AppShell } from "@/components/AppShell";
import { SampleCards } from "@/components/SampleCards";
import { VideoUploader } from "@/components/VideoUploader";

export default function HomePage() {
  return (
    <AppShell activeNav="upload">
      <div className="max-w-5xl mx-auto flex flex-col gap-section">
        {/* Hero Header */}
        <header className="flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-center gap-gutter-sm">
            <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-surface-variant text-on-surface-variant">
              HINGLISH VIDEO → METRIC RECIPE
            </span>
            <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container">
              hi-IN + en-US
            </span>
          </div>
          <h1 className="font-headline text-display-lg-mobile lg:text-display-lg text-on-surface text-balance max-w-3xl">
            Turn Hinglish cooking videos into metric, visual recipes.
          </h1>
          <p className="text-body-lg text-on-surface-variant text-pretty max-w-2xl">
            Upload any home-cooking clip straight to Amazon S3. Amazon Transcribe,
            FFmpeg keyframes, and Bedrock Nova Pro ground vague cues like “thoda
            sa” into exact metric quantities and timestamped checkpoints.
          </p>
        </header>

        {/* Primary Workspace Grid: Dropzone + Instant Samples */}
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
          <VideoUploader />
          <SampleCards />
        </section>

        {/* How It Works: AWS Pipeline Architecture Strip */}
        <section
          id="aws-pipeline"
          className="flex flex-col gap-gutter-md pt-gutter-md border-t border-outline-variant"
        >
          <div className="flex flex-wrap items-baseline justify-between gap-gutter-sm">
            <h2 className="font-headline text-headline-md text-on-surface">
              How the AWS pipeline works
            </h2>
            <span className="font-mono text-mono-md text-on-surface-variant">
              FastAPI · S3 · Transcribe · Bedrock Nova Pro · Strands Agents
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-md items-stretch">
            <article className="h-full bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-lg flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between">
                <span className="material-symbols-outlined text-title-lg text-primary" aria-hidden="true">
                  cloud_upload
                </span>
                <span className="font-mono text-label-sm text-on-surface-variant">
                  STAGE 01
                </span>
              </div>
              <h3 className="font-headline text-title-lg text-on-surface">
                Direct S3 Presigned PUT
              </h3>
              <p className="text-body-md text-on-surface-variant text-pretty">
                Browser requests a presigned S3 URL; the backend mints{" "}
                <span className="font-mono text-body-sm text-on-surface">
                  job_id
                </span>{" "}
                and the browser uploads straight to S3 without proxying video bytes.
              </p>
            </article>

            <article className="h-full bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-lg flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between">
                <span className="material-symbols-outlined text-title-lg text-primary" aria-hidden="true">
                  graphic_eq
                </span>
                <span className="font-mono text-label-sm text-on-surface-variant">
                  STAGE 02
                </span>
              </div>
              <h3 className="font-headline text-title-lg text-on-surface">
                Transcribe + Nova Grounding
              </h3>
              <p className="text-body-md text-on-surface-variant text-pretty">
                <span className="font-mono text-body-sm text-on-surface">
                  POST /api/jobs/&#123;job_id&#125;/process
                </span>{" "}
                runs Amazon Transcribe (
                <span className="font-mono text-body-sm text-on-surface">
                  hi-IN + en-US
                </span>
                ), extracts FFmpeg window keyframes, and grounds speech against frames with Bedrock Nova Pro.
              </p>
            </article>

            <article className="h-full bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-lg flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between">
                <span className="material-symbols-outlined text-title-lg text-primary" aria-hidden="true">
                  verified
                </span>
                <span className="font-mono text-label-sm text-on-surface-variant">
                  STAGE 03
                </span>
              </div>
              <h3 className="font-headline text-title-lg text-on-surface">
                Synced Recipe &amp; Fresh URLs
              </h3>
              <p className="text-body-md text-on-surface-variant text-pretty">
                <span className="font-mono text-body-sm text-on-surface">
                  GET /api/jobs/&#123;job_id&#125;
                </span>{" "}
                streams stage progress, then returns the Pydantic-validated{" "}
                <span className="font-mono text-body-sm text-on-surface">
                  AndaazRecipe
                </span>{" "}
                with fresh presigned video and frame URLs.
              </p>
            </article>
          </div>
        </section>
      </div>
    </AppShell>
  );
}
