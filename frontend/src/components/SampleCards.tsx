"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { formatTimestamp, getSamples, type SampleJob } from "@/lib/api";

export function SampleCards() {
  const [samples, setSamples] = useState<SampleJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getSamples()
      .then((data) => {
        if (!cancelled) {
          setSamples(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : "Could not load sample demos.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="lg:col-span-5 flex flex-col gap-gutter-md">
      <div className="flex items-center justify-between">
        <h2 className="font-headline text-headline-md text-on-surface">
          Instant 1-click demos
        </h2>
        <span className="font-mono text-label-sm text-success">
          GET /api/samples
        </span>
      </div>

      {loading && (
        <div className="bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-lg text-body-sm text-on-surface-variant">
          Loading pre-processed sample recipes...
        </div>
      )}

      {error && (
        <div className="bg-error-container text-on-error-container border border-outline-variant rounded-lg p-gutter-md text-body-sm">
          {error}
        </div>
      )}

      {!loading && !error && samples.length === 0 && (
        <div className="bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-lg text-body-sm text-on-surface-variant">
          No pre-baked samples available yet. Upload a clip on the left to test the pipeline.
        </div>
      )}

      {samples.map((sample, idx) => (
        <article
          key={sample.job_id}
          className="bg-surface-container-lowest border border-outline-variant rounded-lg overflow-hidden shadow-sm flex flex-col"
        >
          <div className="relative h-40 w-full bg-surface-container">
            {sample.thumbnail_url ? (
              <img
                src={sample.thumbnail_url}
                alt={sample.title}
                className="w-full h-full object-cover"
              />
            ) : null}
            <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-inverse-surface text-inverse-on-surface absolute bottom-3 left-3 tabular-nums">
              {formatTimestamp(sample.duration_seconds)} · {sample.language}
            </span>
          </div>
          <div className="p-gutter-md flex flex-col gap-gutter-sm">
            <header>
              <h3 className="font-headline text-title-lg text-on-surface">
                {sample.title}
              </h3>
              <p className="text-body-sm text-on-surface-variant">
                {sample.description}
              </p>
            </header>
            <footer className="flex items-center justify-between pt-gutter-sm border-t border-outline-variant">
              <span className="font-mono text-label-sm text-success">
                {sample.status}
              </span>
              <Link
                href={`/recipe/${encodeURIComponent(sample.job_id)}`}
                className={
                  idx === 0
                    ? "inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container transition-colors duration-state-change"
                    : "inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface font-label text-label-md hover:bg-surface-container transition-colors duration-state-change"
                }
              >
                <span>Open Demo Recipe</span>
              </Link>
            </footer>
          </div>
        </article>
      ))}
    </div>
  );
}
