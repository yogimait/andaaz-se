"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  getJob,
  presignUpload,
  startJobProcess,
  uploadFileDirect,
  type JobDocument,
} from "@/lib/api";

const ALLOWED_TYPES = new Set(["video/mp4", "video/quicktime"]);

export function VideoUploader() {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [phase, setPhase] = useState<
    "idle" | "presigning" | "uploading" | "polling" | "completed" | "failed"
  >("idle");
  const [uploadProgress, setUploadProgress] = useState(0);
  const [job, setJob] = useState<JobDocument | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    if (phase !== "polling" || !job?.job_id) return;

    const timer = setInterval(async () => {
      try {
        const latest = await getJob(job.job_id);
        setJob(latest);
        if (latest.status === "COMPLETED") {
          setPhase("completed");
        } else if (latest.status === "FAILED") {
          setPhase("failed");
          setErrorMessage(
            latest.error?.message ?? "Pipeline failed while processing the video.",
          );
        }
      } catch (err) {
        const msg =
          err instanceof Error ? err.message : "Failed to poll job status.";
        setErrorMessage(msg);
      }
    }, 3000);

    return () => clearInterval(timer);
  }, [phase, job?.job_id]);

  async function handleFileUpload(file: File) {
    setErrorMessage(null);

    const contentType =
      file.type ||
      (file.name.toLowerCase().endsWith(".mov") ? "video/quicktime" : "video/mp4");

    if (!ALLOWED_TYPES.has(contentType)) {
      setErrorMessage("Unsupported format. Please choose an MP4 or MOV video.");
      return;
    }

    setSelectedFile(file);
    setJob(null);
    setUploadProgress(0);
    setPhase("presigning");

    try {
      const presign = await presignUpload({
        filename: file.name,
        content_type: contentType,
        size_bytes: file.size,
      });

      setPhase("uploading");
      await uploadFileDirect(
        presign.upload_url,
        file,
        presign.headers,
        (pct) => setUploadProgress(pct),
      );

      await startJobProcess(presign.job_id);
      const initialDoc = await getJob(presign.job_id);
      setJob(initialDoc);

      if (initialDoc.status === "COMPLETED") {
        setPhase("completed");
      } else if (initialDoc.status === "FAILED") {
        setPhase("failed");
        setErrorMessage(initialDoc.error?.message ?? "Processing failed.");
      } else {
        setPhase("polling");
      }
    } catch (err) {
      setPhase("failed");
      if (err instanceof ApiError) {
        setErrorMessage(`${err.code}: ${err.message}`);
      } else if (err instanceof Error) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage("Upload failed unexpectedly.");
      }
    }
  }

  const isBusy = phase === "presigning" || phase === "uploading" || phase === "polling";

  const overallPercent =
    phase === "presigning"
      ? 5
      : phase === "uploading"
        ? Math.max(10, Math.round(uploadProgress * 0.25))
        : job
          ? Math.max(25, job.progress)
          : 0;

  const badgeText =
    phase === "presigning"
      ? "PRESIGNING"
      : phase === "uploading"
        ? `UPLOADING_S3 (${uploadProgress}%)`
        : job?.status ?? "QUEUED";

  const latestLog =
    phase === "presigning"
      ? "POST /api/uploads/presign → requesting upload slot..."
      : phase === "uploading"
        ? `PUT upload_url → ${uploadProgress}% uploaded`
        : job?.stage_logs?.length
          ? job.stage_logs[job.stage_logs.length - 1].message
          : "Waiting for pipeline telemetry...";

  const stageDone = {
    upload: phase === "polling" || phase === "completed",
    transcribe:
      job?.status === "ANALYZING_VIDEO" || job?.status === "COMPLETED",
    analyze: job?.status === "COMPLETED",
    complete: job?.status === "COMPLETED",
  };

  return (
    <div className="lg:col-span-7 bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-lg shadow-sm flex flex-col gap-gutter-lg">
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h2 className="font-headline text-headline-md text-on-surface">
            Upload a cooking clip
          </h2>
          <p className="text-body-sm text-on-surface-variant">
            Direct-to-S3 presigned PUT · MP4 / MOV up to 100 MB
          </p>
        </div>
        <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-surface-container text-on-surface-variant">
          POST /api/uploads/presign
        </span>
      </div>

      {/* Dropzone Surface */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setIsDragging(false);
          const dropped = e.dataTransfer.files?.[0];
          if (dropped && !isBusy) {
            void handleFileUpload(dropped);
          }
        }}
        onClick={() => {
          if (!isBusy) fileInputRef.current?.click();
        }}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === " ") && !isBusy) {
            e.preventDefault();
            fileInputRef.current?.click();
          }
        }}
        className={`rounded-lg border-2 border-dashed ${
          isDragging ? "border-primary bg-surface-variant/20" : "border-outline-variant bg-surface-container-low"
        } p-gutter-lg sm:p-gutter-xl flex flex-col items-center justify-center text-center gap-gutter-md hover:border-primary transition-colors duration-state-change cursor-pointer`}
      >
        <div className="w-14 h-14 rounded-full bg-surface-variant text-primary flex items-center justify-center">
          <span className="material-symbols-outlined text-headline-lg" aria-hidden="true">
            video_file
          </span>
        </div>
        <div className="flex flex-col gap-gutter-xs max-w-sm">
          <span className="font-headline text-title-lg text-on-surface">
            {selectedFile ? selectedFile.name : "Drop your Hinglish cooking video here"}
          </span>
          <span className="text-body-sm text-on-surface-variant">
            Uploads straight to storage via presigned PUT, starts the pipeline, and streams real-time job status.
          </span>
        </div>
        <div
          className="flex flex-wrap items-center justify-center gap-gutter-sm pt-gutter-xs"
          onClick={(e) => e.stopPropagation()}
        >
          <label className="inline-flex items-center justify-center gap-gutter-sm px-gutter-md sm:px-gutter-lg py-gutter-sm rounded-full bg-primary text-on-primary font-label text-label-lg hover:bg-primary-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary transition-colors duration-state-change cursor-pointer">
            <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
              cloud_upload
            </span>
            <span>{isBusy ? "Processing..." : "Choose MP4 / MOV"}</span>
            <input
              ref={fileInputRef}
              type="file"
              accept="video/mp4,video/quicktime"
              disabled={isBusy}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void handleFileUpload(file);
              }}
              className="sr-only"
            />
          </label>
        </div>
      </div>

      {/* Error Banner */}
      {errorMessage && (
        <div className="rounded-md bg-error-container text-on-error-container px-gutter-md py-gutter-sm text-body-sm flex items-center gap-gutter-sm">
          <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
            error
          </span>
          <span>{errorMessage}</span>
        </div>
      )}

      {/* Live Pipeline Panel */}
      {phase !== "idle" && (
        <div className="rounded-lg bg-surface-container-low border border-outline-variant p-gutter-md flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
            <div className="flex items-center gap-gutter-sm">
              <span
                className={`inline-block w-2.5 h-2.5 rounded-full ${
                  phase === "completed"
                    ? "bg-success"
                    : phase === "failed"
                      ? "bg-error"
                      : "bg-secondary-container"
                }`}
              />
              <span className="font-mono text-mono-md text-on-surface tabular-nums">
                {job?.job_id ?? "allocating job_id"} · {selectedFile?.name}
              </span>
            </div>
            <span
              className={`font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full ${
                phase === "completed"
                  ? "bg-success-container text-on-success-container"
                  : phase === "failed"
                    ? "bg-error-container text-on-error-container"
                    : "bg-surface-variant text-on-surface-variant"
              }`}
            >
              {badgeText}
            </span>
          </div>

          {/* Progress Bar */}
          <div className="w-full h-2 rounded-full bg-surface-container-highest overflow-hidden">
            <div
              className={`h-full rounded-full transition-all duration-surface-enter ${
                phase === "failed" ? "bg-error" : phase === "completed" ? "bg-success" : "bg-primary"
              }`}
              style={{ width: `${overallPercent}%` }}
            />
          </div>

          {/* 4 Pipeline Stages */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-sm">
            <div
              className={`p-gutter-sm rounded-md bg-surface-container-lowest border ${
                stageDone.upload
                  ? "border-success"
                  : phase === "uploading" || phase === "presigning"
                    ? "border-primary"
                    : "border-outline-variant opacity-60"
              } flex flex-col gap-gutter-xs`}
            >
              <span className="font-mono text-label-sm text-on-surface-variant">
                01 · S3 PUT
              </span>
              <span className="text-body-sm text-on-surface">Presigned URL</span>
            </div>

            <div
              className={`p-gutter-sm rounded-md bg-surface-container-lowest border ${
                stageDone.transcribe
                  ? "border-success"
                  : job?.status === "TRANSCRIBING" || job?.status === "QUEUED"
                    ? "border-primary"
                    : "border-outline-variant opacity-60"
              } flex flex-col gap-gutter-xs`}
            >
              <span className="font-mono text-label-sm text-on-surface-variant">
                02 · TRANSCRIBE
              </span>
              <span className="text-body-sm text-on-surface">hi-IN + en-US</span>
            </div>

            <div
              className={`p-gutter-sm rounded-md bg-surface-container-lowest border ${
                stageDone.analyze
                  ? "border-success"
                  : job?.status === "ANALYZING_VIDEO"
                    ? "border-primary"
                    : "border-outline-variant opacity-60"
              } flex flex-col gap-gutter-xs`}
            >
              <span className="font-mono text-label-sm text-on-surface-variant">
                03 · FRAMES
              </span>
              <span className="text-body-sm text-on-surface">Window Keyframes</span>
            </div>

            <div
              className={`p-gutter-sm rounded-md bg-surface-container-lowest border ${
                stageDone.complete
                  ? "border-success"
                  : job?.status === "ANALYZING_VIDEO"
                    ? "border-primary"
                    : "border-outline-variant opacity-60"
              } flex flex-col gap-gutter-xs`}
            >
              <span className="font-mono text-label-sm text-on-surface-variant">
                04 · NOVA PRO
              </span>
              <span className="text-body-sm text-on-surface">Strands Grounding</span>
            </div>
          </div>

          {/* Live Telemetry Log + Open CTA */}
          <div className="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-xs border-t border-outline-variant">
            <span className="font-mono text-mono-md text-on-surface-variant">
              {latestLog}
            </span>
            {job?.job_id && (
              <Link
                href={`/recipe/${encodeURIComponent(job.job_id)}`}
                className={`inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full font-label text-label-md transition-opacity duration-state-change ${
                  phase === "completed"
                    ? "bg-success text-on-success hover:opacity-90"
                    : "bg-primary text-on-primary hover:bg-primary-container"
                }`}
              >
                <span>
                  {phase === "completed"
                    ? "Open Structured Recipe"
                    : "Track in Studio"}
                </span>
                <span className="material-symbols-outlined text-body-lg" aria-hidden="true">
                  arrow_forward
                </span>
              </Link>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
