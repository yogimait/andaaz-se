"use client";

import Link from "next/link";
import { useState } from "react";

interface AppShellProps {
  activeNav: "upload" | "studio";
  activeJobId?: string;
  children: React.ReactNode;
}

export function AppShell({
  activeNav,
  activeJobId,
  children,
}: AppShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const studioHref = activeJobId
    ? `/recipe/${encodeURIComponent(activeJobId)}`
    : null;

  return (
    <div className="min-h-screen flex flex-col lg:flex-row">
      {/* Left Rail Navigation */}
      <aside className="w-full lg:w-64 shrink-0 bg-surface-container-low border-b lg:border-b-0 lg:border-r border-outline-variant p-gutter-lg flex flex-col gap-gutter-lg">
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

          {studioHref && (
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
          )}
        </nav>
      </aside>

      {/* Main Content */}
      <main className="flex-1 p-gutter-lg lg:p-gutter-xl">{children}</main>
    </div>
  );
}
