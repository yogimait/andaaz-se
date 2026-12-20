"use client";

import type { JobDocument, JobStatus } from "@/lib/api";

interface PipelineTrackerProps {
  job: JobDocument;
}

const STAGES: { key: JobStatus; label: string; sub: string }[] = [
  { key: "QUEUED", label: "01 · QUEUED", sub: "Upload slot & media check" },
  { key: "TRANSCRIBING", label: "02 · TRANSCRIBE", sub: "Amazon Transcribe (hi-IN + en-US)" },
  { key: "ANALYZING_VIDEO", label: "03 · ANALYZING", sub: "FFmpeg frames + Nova Pro" },
  { key: "COMPLETED", label: "04 · COMPLETED", sub: "AndaazRecipe ready" },
];

const ORDER: Record<JobStatus, number> = {
  QUEUED: 0,
  TRANSCRIBING: 1,
  ANALYZING_VIDEO: 2,
  COMPLETED: 3,
  FAILED: -1,
};

export function PipelineTracker({ job }: PipelineTrackerProps) {
  const currentOrder = ORDER[job.status];
  const isFailed = job.status === "FAILED";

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
            {isFailed ? "Pipeline Failed" : "Processing Cooking Video"}
          </h2>
        </div>
        <span
          className={`font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full ${
            isFailed
              ? "bg-error-container text-on-error-container"
              : "bg-surface-variant text-on-surface-variant"
          }`}
        >
          {job.status} · {job.progress}%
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

      {/* Error Box */}
      {isFailed && job.error && (
        <div className="rounded-md bg-error-container text-on-error-container p-gutter-md text-body-sm">
          <strong className="font-mono">{job.error.code}:</strong>{" "}
          {job.error.message}
        </div>
      )}

      {/* Stage Logs */}
      {job.stage_logs.length > 0 && (
        <div className="rounded-md bg-surface-container-low border border-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
          <span className="font-mono text-label-sm text-on-surface-variant">
            STAGE LOGS (POLLING EVERY 3S)
          </span>
          <ul className="flex flex-col gap-gutter-xs">
            {job.stage_logs.map((entry, idx) => (
              <li
                key={`${entry.at}-${idx}`}
                className="font-mono text-mono-md text-on-surface flex flex-wrap gap-gutter-sm"
              >
                <span className="text-on-surface-variant">
                  [{entry.status}]
                </span>
                <span>{entry.message}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
