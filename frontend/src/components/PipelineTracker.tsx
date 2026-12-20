"use client";

import { WaitCompanion } from "@/components/WaitCompanion";
import type { JobDocument, JobStatus } from "@/lib/api";

interface PipelineTrackerProps {
  job: JobDocument;
}

const STAGES: { key: JobStatus; label: string; sub: string }[] = [
  { key: "QUEUED", label: "01 · UPLOAD", sub: "Sending your clip" },
  { key: "TRANSCRIBING", label: "02 · LISTEN", sub: "Following the cook's cues" },
  { key: "ANALYZING_VIDEO", label: "03 · WATCH", sub: "Measuring ingredients" },
  { key: "COMPLETED", label: "04 · RECIPE", sub: "Recipe ready" },
];

const ORDER: Record<JobStatus, number> = {
  QUEUED: 0,
  TRANSCRIBING: 1,
  ANALYZING_VIDEO: 2,
  COMPLETED: 3,
  FAILED: -1,
};

const STAGE_MESSAGE: Record<JobStatus, string> = {
  QUEUED: "Getting your clip ready…",
  TRANSCRIBING: "Listening closely to the cook…",
  ANALYZING_VIDEO: "Finding key moments and measuring ingredients…",
  COMPLETED: "Your recipe is ready!",
  FAILED: "We couldn't finish this recipe.",
};

export function PipelineTracker({ job }: PipelineTrackerProps) {
  const currentOrder = ORDER[job.status];
  const isFailed = job.status === "FAILED";
  const startedAt = Date.parse(job.created_at) || Date.now();

  return (
    <section className="bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-lg shadow-sm flex flex-col gap-gutter-md">
      <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
        <div className="flex items-center gap-gutter-sm">
          <span
            className={`inline-block w-2.5 h-2.5 rounded-full ${
              isFailed ? "bg-error" : "bg-secondary-container"
            }`}
          />
          <h2 className="font-headline text-headline-md text-on-surface">
            {isFailed ? "Something went wrong" : "Cooking your recipe"}
          </h2>
        </div>
        <span
          className={`font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full ${
            isFailed
              ? "bg-error-container text-on-error-container"
              : "bg-surface-variant text-on-surface-variant"
          }`}
        >
          {isFailed ? STAGE_MESSAGE.FAILED : `${Math.max(0, Math.min(100, job.progress))}% complete`}
        </span>
      </div>

      {/* Progress bar */}
      <div className="w-full h-2 rounded-full bg-surface-container-highest overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-surface-enter ${
            isFailed ? "bg-error" : "bg-primary"
          }`}
          style={{ width: `${Math.max(5, job.progress)}%` }}
        />
      </div>

      {/* Stage Grid */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-sm">
        {STAGES.map((stage, idx) => {
          const isDone = !isFailed && currentOrder > idx;
          const isActive = !isFailed && currentOrder === idx;
          return (
            <div
              key={stage.key}
              className={`p-gutter-sm rounded-md bg-surface-container-low border flex flex-col gap-gutter-xs ${
                isDone
                  ? "border-success"
                  : isActive
                    ? "border-primary"
                    : "border-outline-variant opacity-60"
              }`}
            >
              <span className="font-mono text-label-sm text-on-surface-variant">
                {stage.label}
              </span>
              <span className="text-body-sm text-on-surface">{stage.sub}</span>
            </div>
          );
        })}
      </div>

      {!isFailed && (
        <>
          <p className="text-body-sm text-on-surface-variant">{STAGE_MESSAGE[job.status]}</p>
          <WaitCompanion startedAt={startedAt} />
        </>
      )}

      {isFailed && job.error && (
        <div className="rounded-md bg-error-container text-on-error-container p-gutter-md text-body-sm">
          {job.error.message}
        </div>
      )}
    </section>
  );
}
