"use client";

import { useEffect, useState } from "react";
import { TicTacToe } from "@/components/TicTacToe";

const ESTIMATED_TOTAL_SECONDS = 200;
const ACTIVITIES = [
  "Brewing the masala…",
  "Cooking up something good…",
  "Grilling the aromatics…",
  "Salting to taste…",
  "Simmering the gravy…",
  "Tempering the tadka…",
  "Roasting the whole spices…",
  "Sautéing the onions…",
  "Tasting for balance…",
  "Plating your recipe…",
];

interface WaitCompanionProps {
  startedAt: number;
  showGame?: boolean;
}

export function WaitCompanion({ startedAt, showGame = true }: WaitCompanionProps) {
  // Starts at `startedAt` on the server and ticks on the client to avoid hydration drift.
  const [now, setNow] = useState(startedAt);

  useEffect(() => {
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [startedAt]);

  const elapsed = Math.max(0, Math.floor((now - startedAt) / 1000));
  const remaining = Math.max(0, ESTIMATED_TOTAL_SECONDS - elapsed);
  const etaLabel =
    remaining <= 5
      ? "Almost there — finishing touches…"
      : remaining >= 60
        ? `About ${Math.floor(remaining / 60)} min ${remaining % 60} sec left`
        : `About ${remaining} sec left`;
  const activity =
    ACTIVITIES[(Math.floor(elapsed / 3) + (Math.max(0, startedAt) % ACTIVITIES.length)) % ACTIVITIES.length] ??
    ACTIVITIES[0];

  return (
    <div className="flex flex-col gap-gutter-md">
      <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
        <div className="flex items-center gap-gutter-sm">
          <span
            className="material-symbols-outlined text-title-lg text-primary animate-spin"
            aria-hidden="true"
          >
            progress_activity
          </span>
          <div>
            <p className="font-label text-label-lg text-on-surface">{activity}</p>
            <p className="text-body-sm text-on-surface-variant">
              Estimated time left: <span className="font-mono tabular-nums">{etaLabel}</span>
            </p>
          </div>
        </div>
        <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-surface-variant text-on-surface-variant">
          Good things take a little time
        </span>
      </div>

      {showGame ? <TicTacToe /> : null}
    </div>
  );
}
