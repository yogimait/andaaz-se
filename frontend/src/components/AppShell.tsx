"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getHealth, type HealthResponse } from "@/lib/api";

interface AppShellProps {
  activeNav: "upload" | "studio";
  activeJobId?: string;
  activeJobStatus?: string;
  telemetryNote?: string;
  children: React.ReactNode;
}

export function AppShell({
  activeNav,
  activeJobId,
  activeJobStatus,
  telemetryNote,
  children,
}: AppShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getHealth()
      .then((res) => {
        if (!cancelled) {
          setHealth(res);
          setHealthError(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setHealthError(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const studioHref = activeJobId
    ? `/recipe/${encodeURIComponent(activeJobId)}`
    : "/recipe/sample-gajar-halwa";

  const statusDotClass = healthError
    ? "bg-error"
    : activeJobStatus === "FAILED"
      ? "bg-error"
      : activeJobStatus && activeJobStatus !== "COMPLETED"
        ? "bg-secondary-container"
        : "bg-success";

  const statusTextClass = healthError
    ? "text-error"
    : activeJobStatus === "FAILED"
      ? "text-error"
      : "text-success";

  const statusLabel = healthError
    ? "BACKEND OFFLINE"
    : activeJobStatus
      ? activeJobStatus
      : health?.use_stubs
        ? "API READY (STUB MODE)"
        : "AWS STACK READY";

  return (
    <div className="min-h-screen flex flex-col lg:flex-row">
      {/* Left Rail Navigation */}
      <aside className="w-full lg:w-64 shrink-0 bg-surface-container-low border-b lg:border-b-0 lg:border-r border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-lg">
        <div className="flex flex-col gap-gutter-lg">
          {/* Brand Mark */}
          <div className="flex items-center justify-between lg:justify-start gap-gutter-sm">
            <Link href="/" className="flex items-center gap-gutter-sm">
              <div className="w-10 h-10 rounded-md bg-primary text-on-primary flex items-center justify-center shrink-0">
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  skillet
                </span>
              </div>
              <div>
                <span className="font-headline text-title-lg text-on-surface block">
                  Andaaz
                </span>
                <span className="font-mono text-label-sm text-on-surface-variant block">
                  Winter Hacks 2026
                </span>
              </div>
            </Link>
            <button
              type="button"
              aria-label="Toggle navigation"
              onClick={() => setMobileOpen((prev) => !prev)}
              className="lg:hidden inline-flex items-center justify-center w-10 h-10 rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface"
            >
              <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                {mobileOpen ? "close" : "menu"}
              </span>
            </button>
          </div>

          {/* Primary Navigation */}
          <nav
            aria-label="Main navigation"
            className={`${mobileOpen ? "flex" : "hidden"} lg:flex flex-col gap-gutter-xs`}
          >
            <Link
              href="/"
              className={
                activeNav === "upload"
                  ? "flex items-center gap-gutter-sm px-gutter-md py-gutter-sm rounded-full bg-surface-container-lowest text-primary border border-outline-variant font-label text-label-lg"
                  : "flex items-center gap-gutter-sm px-gutter-md py-gutter-sm rounded-full text-on-surface-variant hover:bg-surface-container hover:text-on-surface font-label text-label-lg transition-colors duration-state-change"
              }
            >
              <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                cloud_upload
              </span>
              <span>Upload &amp; Samples</span>
            </Link>

            <Link
              href={studioHref}
              className={
                activeNav === "studio"
                  ? "flex items-center gap-gutter-sm px-gutter-md py-gutter-sm rounded-full bg-surface-container-lowest text-primary border border-outline-variant font-label text-label-lg"
                  : "flex items-center gap-gutter-sm px-gutter-md py-gutter-sm rounded-full text-on-surface-variant hover:bg-surface-container hover:text-on-surface font-label text-label-lg transition-colors duration-state-change"
              }
            >
              <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                restaurant_menu
              </span>
              <span>Recipe Studio</span>
            </Link>

            <Link
              href="/#aws-pipeline"
              className="flex items-center gap-gutter-sm px-gutter-md py-gutter-sm rounded-full text-on-surface-variant hover:bg-surface-container hover:text-on-surface font-label text-label-lg transition-colors duration-state-change"
            >
              <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                hub
              </span>
              <span>AWS Architecture</span>
            </Link>
          </nav>
        </div>

        {/* Backend / Job Telemetry Card */}
        <div className="hidden lg:flex flex-col gap-gutter-sm p-gutter-md rounded-lg bg-surface-container-lowest border border-outline-variant">
          <div className="flex items-center gap-gutter-xs">
            <span
              className={`inline-block w-2.5 h-2.5 rounded-full ${statusDotClass}`}
              aria-hidden="true"
            />
            <span className={`font-mono text-label-sm ${statusTextClass}`}>
              {statusLabel}
            </span>
          </div>

          {activeJobId ? (
            <>
              <p className="font-mono text-mono-md text-on-surface tabular-nums break-all">
                GET /api/jobs/{activeJobId}
              </p>
              <p className="text-body-sm text-on-surface-variant text-pretty">
                {telemetryNote ?? "Fresh presigned video & keyframe URLs active."}
              </p>
            </>
          ) : (
            <>
              <p className="text-body-sm text-on-surface-variant text-pretty">
                {healthError
                  ? "Start FastAPI at port 8000 to connect."
                  : `WeMakeDevs × AWS Builder Center · v${health?.version ?? "0.1.0"}`}
              </p>
              <div className="flex flex-wrap gap-gutter-xs pt-gutter-xs border-t border-outline-variant">
                <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-surface-container text-on-surface-variant">
                  S3
                </span>
                <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-surface-container text-on-surface-variant">
                  Transcribe
                </span>
                <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-surface-container text-on-surface-variant">
                  Nova Pro
                </span>
                <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-surface-container text-on-surface-variant">
                  Strands
                </span>
              </div>
            </>
          )}
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 p-gutter-lg lg:p-gutter-xl">{children}</main>
    </div>
  );
}
