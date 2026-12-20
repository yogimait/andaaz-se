"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { formatTimestamp, type AndaazRecipe } from "@/lib/api";

interface SyncedVideoPlayerProps {
  videoUrl?: string;
  recipe: AndaazRecipe;
  currentTime: number;
  seekVersion: number;
  onTimeUpdate: (sec: number) => void;
  onSeek: (sec: number) => void;
}

export function SyncedVideoPlayer({
  videoUrl,
  recipe,
  currentTime,
  seekVersion,
  onTimeUpdate,
  onSeek,
}: SyncedVideoPlayerProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [videoReady, setVideoReady] = useState(false);
  const [videoFailed, setVideoFailed] = useState(false);
  const [duration, setDuration] = useState(() => {
    const lastStep = recipe.steps[recipe.steps.length - 1];
    return lastStep ? Math.max(60, Math.ceil(lastStep.end_timestamp)) : 120;
  });

  const checkpoints = useMemo(
    () =>
      recipe.steps.flatMap((step) =>
        step.checkpoints.map((cp) => ({
          ...cp,
          stepNumber: step.step_number,
          stepTitle: step.title,
        })),
      ),
    [recipe.steps],
  );

  // Determine the closest active step and checkpoint for caption & fallback frame
  const activeStep = useMemo(() => {
    const match = recipe.steps.find(
      (s) => currentTime >= s.start_timestamp && currentTime <= s.end_timestamp,
    );
    return match ?? recipe.steps[0];
  }, [recipe.steps, currentTime]);

  const activeCheckpoint = useMemo(() => {
    if (checkpoints.length === 0) return null;
    let best = checkpoints[0];
    let bestDist = Math.abs(best.timestamp_seconds - currentTime);
    for (const cp of checkpoints) {
      const d = Math.abs(cp.timestamp_seconds - currentTime);
      if (d < bestDist) {
        best = cp;
        bestDist = d;
      }
    }
    return best;
  }, [checkpoints, currentTime]);

  useEffect(() => {
    setVideoReady(false);
    setVideoFailed(false);
    setIsPlaying(false);
  }, [videoUrl]);

  // Sync external seeks into the HTML5 <video> element
  useEffect(() => {
    const el = videoRef.current;
    if (!el || !videoReady) return;
    if (Math.abs(el.currentTime - currentTime) > 0.5) {
      el.currentTime = currentTime;
    }
  }, [seekVersion, currentTime, videoReady]);

  // Fallback timer playback when video stream is stubbed/unavailable
  useEffect(() => {
    if (!isPlaying || (videoReady && !videoFailed)) return;
    const timer = setInterval(() => {
      onTimeUpdate(currentTime + 1 >= duration ? 0 : currentTime + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [isPlaying, videoReady, videoFailed, currentTime, duration, onTimeUpdate]);

  function togglePlay() {
    const el = videoRef.current;
    if (el && videoReady && !videoFailed) {
      if (el.paused) {
        void el.play();
        setIsPlaying(true);
      } else {
        el.pause();
        setIsPlaying(false);
      }
    } else {
      setIsPlaying((prev) => !prev);
    }
  }

  return (
    <article className="bg-surface-container-lowest border border-outline-variant rounded-lg overflow-hidden shadow-sm flex flex-col">
      <div className="relative aspect-video bg-inverse-surface overflow-hidden">
        {videoUrl && !videoFailed ? (
          <video
            ref={videoRef}
            src={videoUrl}
            playsInline
            preload="metadata"
            onLoadedMetadata={(e) => {
              const vid = e.currentTarget;
              if (Number.isFinite(vid.duration) && vid.duration > 0) {
                setDuration(Math.ceil(vid.duration));
              }
              setVideoReady(true);
              if (currentTime > 0) {
                vid.currentTime = currentTime;
              }
            }}
            onTimeUpdate={(e) => {
              onTimeUpdate(Math.floor(e.currentTarget.currentTime));
            }}
            onPlay={() => setIsPlaying(true)}
            onPause={() => setIsPlaying(false)}
            onError={() => setVideoFailed(true)}
            className="w-full h-full object-cover"
          />
        ) : null}

        {/* Fallback frame display when video stream is unavailable (e.g. stub mode) */}
        {(!videoUrl || videoFailed || !videoReady) && activeCheckpoint?.frame_url ? (
          <img
            src={activeCheckpoint.frame_url}
            alt={activeCheckpoint.state_description}
            className="w-full h-full object-cover absolute inset-0"
          />
        ) : null}

        <div className="absolute inset-x-0 bottom-0 p-gutter-md bg-inverse-surface/85 text-inverse-on-surface flex flex-col gap-gutter-xs z-10">
          <div className="flex items-center justify-between gap-gutter-sm">
            <span className="text-label-md text-inverse-on-surface truncate">
              {activeStep
                ? `Step ${String(activeStep.step_number).padStart(2, "0")} · ${activeStep.title}`
                : recipe.recipe_title}
            </span>
            <span className="font-mono text-label-sm text-inverse-primary tabular-nums shrink-0">
              {formatTimestamp(currentTime)} / {formatTimestamp(duration)}
            </span>
          </div>
          <input
            type="range"
            min={0}
            max={duration}
            value={Math.min(duration, Math.max(0, currentTime))}
            aria-label="Video timestamp scrubber"
            onChange={(e) => onSeek(Number(e.target.value))}
            className="w-full accent-primary cursor-pointer"
          />
        </div>
      </div>

      {/* Transport Controls */}
      <div className="p-gutter-md flex items-center justify-between gap-gutter-sm border-b border-outline-variant">
        <div className="flex items-center gap-gutter-sm">
          <button
            type="button"
            onClick={togglePlay}
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container transition-colors duration-state-change cursor-pointer"
          >
            <span className="material-symbols-outlined text-body-lg" aria-hidden="true">
              {isPlaying ? "pause" : "play_arrow"}
            </span>
            <span>{isPlaying ? "Pause" : "Play Synced"}</span>
          </button>
          <button
            type="button"
            aria-label="Back 5 seconds"
            onClick={() => onSeek(Math.max(0, currentTime - 5))}
            className="inline-flex items-center justify-center px-gutter-sm py-gutter-xs rounded-full bg-surface-container border border-outline-variant text-on-surface font-mono text-label-sm hover:bg-surface-container-high cursor-pointer"
          >
            −5s
          </button>
        </div>
        <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-surface-variant text-on-surface-variant tabular-nums">
          {videoFailed ? "Frame Preview Mode" : "Synced Player"}
        </span>
      </div>

      {/* Visual Checkpoint Strip */}
      {checkpoints.length > 0 && (
        <div className="p-gutter-md flex flex-col gap-gutter-sm">
          <span className="text-label-md text-on-surface-variant">
            Visual checkpoints (click to seek)
          </span>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-gutter-sm">
            {checkpoints.map((cp, idx) => {
              const isSelected =
                activeCheckpoint?.timestamp_seconds === cp.timestamp_seconds;
              return (
                <button
                  key={`${cp.frame_key}-${idx}`}
                  type="button"
                  onClick={() => onSeek(cp.timestamp_seconds)}
                  className={`text-left rounded-md overflow-hidden transition-colors duration-state-change cursor-pointer bg-surface-container-low ${
                    isSelected
                      ? "border-2 border-primary"
                      : "border border-outline-variant hover:border-primary"
                  }`}
                >
                  {cp.frame_url ? (
                    <img
                      src={cp.frame_url}
                      alt={cp.state_description}
                      className="w-full h-16 object-cover"
                    />
                  ) : null}
                  <div className="p-gutter-xs flex items-center justify-between gap-gutter-xs">
                    <span className="font-mono text-label-sm text-primary tabular-nums">
                      {formatTimestamp(cp.timestamp_seconds)}
                    </span>
                    <span className="text-body-sm text-on-surface-variant truncate">
                      Step {cp.stepNumber}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </article>
  );
}
