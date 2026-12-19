"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { AskDadiChat } from "@/components/AskDadiChat";
import { PipelineTracker } from "@/components/PipelineTracker";
import { RecipeInspector } from "@/components/RecipeInspector";
import { SyncedVideoPlayer } from "@/components/SyncedVideoPlayer";
import {
  ApiError,
  getJob,
  getSamples,
  type JobDocument,
  type SampleJob,
} from "@/lib/api";

export default function RecipeStudioPage() {
  const params = useParams<{ jobId: string }>();
  const jobId = decodeURIComponent(params.jobId);

  const [job, setJob] = useState<JobDocument | null>(null);
  const [samples, setSamples] = useState<SampleJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [currentTime, setCurrentTime] = useState(0);
  const [seekVersion, setSeekVersion] = useState(0);

  const handleSeek = useCallback((sec: number) => {
    setCurrentTime(Math.max(0, Math.floor(sec)));
    setSeekVersion((v) => v + 1);
  }, []);

  // Load sample switcher options
  useEffect(() => {
    getSamples()
      .then(setSamples)
      .catch(() => {
        // Non-critical for non-sample jobs
      });
  }, []);

  // Fetch and poll job document every 3s until COMPLETED or FAILED
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setInterval> | null = null;

    async function fetchStatus() {
      try {
        const doc = await getJob(jobId);
        if (cancelled) return;
        setJob(doc);
        setError(null);
        setLoading(false);

        if (doc.status === "COMPLETED" || doc.status === "FAILED") {
          if (timer) {
            clearInterval(timer);
            timer = null;
          }
        }
      } catch (err) {
        if (cancelled) return;
        setLoading(false);
        if (err instanceof ApiError) {
          setError(`${err.code}: ${err.message}`);
        } else if (err instanceof Error) {
          setError(err.message);
        } else {
          setError("Could not load job.");
        }
        if (timer) {
          clearInterval(timer);
          timer = null;
        }
      }
    }

    void fetchStatus();
    timer = setInterval(() => {
      void fetchStatus();
    }, 3000);

    return () => {
      cancelled = true;
      if (timer) clearInterval(timer);
    };
  }, [jobId]);

  const recipe = job?.recipe ?? null;

  return (
    <AppShell
      activeNav="studio"
      activeJobId={jobId}
      activeJobStatus={job?.status}
      telemetryNote={
        job?.status === "COMPLETED"
          ? "Fresh presigned video & keyframe URLs active."
          : "Polling GET /api/jobs/{job_id} every 3s..."
      }
    >
      <div className="max-w-6xl mx-auto flex flex-col gap-gutter-lg">
        {/* Contextual Recipe Header */}
        <header className="flex flex-col gap-gutter-md pb-gutter-md border-b border-outline-variant">
          <div className="flex flex-wrap items-center justify-between gap-gutter-md no-print">
            <div className="flex flex-wrap items-center gap-gutter-sm">
              <Link
                href="/"
                className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface font-label text-label-md hover:bg-surface-container transition-colors duration-state-change"
              >
                <span className="material-symbols-outlined text-body-lg" aria-hidden="true">
                  arrow_back
                </span>
                <span>All Videos</span>
              </Link>
              <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container">
                {job?.status ?? "LOADING"}
              </span>
            </div>

            {/* Sample Switcher + Print */}
            <div className="flex flex-wrap items-center gap-gutter-sm">
              {samples.length > 0 && (
                <div className="inline-flex items-center p-gutter-xs rounded-full bg-surface-container border border-outline-variant">
                  {samples.map((s) => {
                    const isCurrent = s.job_id === jobId;
                    return (
                      <Link
                        key={s.job_id}
                        href={`/recipe/${encodeURIComponent(s.job_id)}`}
                        className={
                          isCurrent
                            ? "px-gutter-md py-gutter-xs rounded-full bg-surface-container-lowest text-primary shadow-sm font-label text-label-md"
                            : "px-gutter-md py-gutter-xs rounded-full text-on-surface-variant hover:text-on-surface font-label text-label-md"
                        }
                      >
                        {s.title}
                      </Link>
                    );
                  })}
                </div>
              )}
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface font-label text-label-md hover:bg-surface-container transition-colors duration-state-change cursor-pointer"
              >
                <span className="material-symbols-outlined text-body-lg" aria-hidden="true">
                  print
                </span>
                <span>Print Card</span>
              </button>
            </div>
          </div>

          <div className="flex flex-wrap items-end justify-between gap-gutter-md">
            <div>
              <h1 className="font-headline text-headline-lg text-on-surface">
                {recipe ? recipe.recipe_title : `Job ${jobId}`}
              </h1>
              <p className="text-body-md text-on-surface-variant">
                {recipe
                  ? `Cuisine: ${recipe.cuisine_region} · Servings: ${recipe.servings} · Prep: ${recipe.prep_time_minutes} min · Cook: ${recipe.cook_time_minutes} min`
                  : "Waiting for structured AndaazRecipe output..."}
              </p>
            </div>
            <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-surface-variant text-on-surface-variant">
              Bedrock Nova Pro Grounded
            </span>
          </div>
        </header>

        {loading && (
          <div className="bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-xl text-body-md text-on-surface-variant">
            Loading job {jobId}...
          </div>
        )}

        {error && (
          <div className="bg-error-container text-on-error-container border border-outline-variant rounded-lg p-gutter-lg flex flex-col gap-gutter-sm">
            <span className="font-headline text-title-lg">
              Unable to load recipe job
            </span>
            <p className="text-body-md">{error}</p>
            <div>
              <Link
                href="/"
                className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-primary text-on-primary font-label text-label-md"
              >
                Back to Upload &amp; Samples
              </Link>
            </div>
          </div>
        )}

        {!loading && !error && job && job.status !== "COMPLETED" && (
          <PipelineTracker job={job} />
        )}

        {!loading && !error && job && job.status === "COMPLETED" && recipe && (
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
            {/* Left 5 Cols: Synced Video Player + Ask Dadi's Video */}
            <div className="lg:col-span-5 flex flex-col gap-gutter-lg lg:sticky lg:top-6">
              <SyncedVideoPlayer
                videoUrl={job.video_url}
                recipe={recipe}
                currentTime={currentTime}
                seekVersion={seekVersion}
                onTimeUpdate={setCurrentTime}
                onSeek={handleSeek}
              />
              <AskDadiChat jobId={job.job_id} onSeek={handleSeek} />
            </div>

            {/* Right 7 Cols: Tabbed Recipe Inspector */}
            <div className="lg:col-span-7 flex flex-col gap-gutter-md">
              <RecipeInspector
                recipe={recipe}
                job={job}
                currentTime={currentTime}
                onSeek={handleSeek}
              />
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
}
