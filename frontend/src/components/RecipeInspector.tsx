"use client";

import { useState } from "react";
import { formatTimestamp, type AndaazRecipe, type JobDocument } from "@/lib/api";

interface RecipeInspectorProps {
  recipe: AndaazRecipe;
  job: JobDocument;
  currentTime: number;
  onSeek: (sec: number) => void;
}

type TabKey = "steps" | "ingredients" | "transcript";

export function RecipeInspector({
  recipe,
  job,
  currentTime,
  onSeek,
}: RecipeInspectorProps) {
  const [activeTab, setActiveTab] = useState<TabKey>("steps");

  return (
    <div className="w-full flex flex-col gap-gutter-md">
      {/* Tab List */}
      <div
        role="tablist"
        aria-label="Recipe Studio views"
        className="inline-flex flex-wrap items-center gap-gutter-xs p-gutter-xs rounded-full bg-surface-container border border-outline-variant self-start no-print"
      >
        <button
          role="tab"
          type="button"
          aria-selected={activeTab === "steps"}
          onClick={() => setActiveTab("steps")}
          className={`inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full font-label text-label-lg transition-colors duration-state-change cursor-pointer ${
            activeTab === "steps"
              ? "bg-surface-container-lowest text-primary shadow-sm"
              : "text-on-surface-variant hover:text-on-surface"
          }`}
        >
          <span className="material-symbols-outlined text-body-lg" aria-hidden="true">
            format_list_numbered
          </span>
          <span>Steps &amp; Frames</span>
        </button>

        <button
          role="tab"
          type="button"
          aria-selected={activeTab === "ingredients"}
          onClick={() => setActiveTab("ingredients")}
          className={`inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full font-label text-label-lg transition-colors duration-state-change cursor-pointer ${
            activeTab === "ingredients"
              ? "bg-surface-container-lowest text-primary shadow-sm"
              : "text-on-surface-variant hover:text-on-surface"
          }`}
        >
          <span className="material-symbols-outlined text-body-lg" aria-hidden="true">
            scale
          </span>
          <span>Metric Ingredients</span>
        </button>

        <button
          role="tab"
          type="button"
          aria-selected={activeTab === "transcript"}
          onClick={() => setActiveTab("transcript")}
          className={`inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full font-label text-label-lg transition-colors duration-state-change cursor-pointer ${
            activeTab === "transcript"
              ? "bg-surface-container-lowest text-primary shadow-sm"
              : "text-on-surface-variant hover:text-on-surface"
          }`}
        >
          <span className="material-symbols-outlined text-body-lg" aria-hidden="true">
            compare
          </span>
          <span>Raw vs. Andaaz Se</span>
        </button>
      </div>

      {/* Panel 1: Steps & Frames */}
      {activeTab === "steps" && (
        <div role="tabpanel" className="flex flex-col gap-gutter-md">
          {recipe.steps.map((step) => {
            const isActive =
              currentTime >= step.start_timestamp &&
              currentTime <= step.end_timestamp;
            const firstCp = step.checkpoints[0];
            const seekTarget = firstCp
              ? firstCp.timestamp_seconds
              : step.start_timestamp;

            return (
              <div
                key={step.step_number}
                role="button"
                tabIndex={0}
                onClick={() => onSeek(seekTarget)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSeek(seekTarget);
                  }
                }}
                className={`bg-surface-container-lowest rounded-lg p-gutter-lg hover:border-primary transition-colors duration-state-change cursor-pointer flex flex-col sm:flex-row gap-gutter-md items-start ${
                  isActive
                    ? "border-2 border-primary"
                    : "border border-outline-variant"
                }`}
              >
                {firstCp?.frame_url ? (
                  <img
                    src={firstCp.frame_url}
                    alt={firstCp.state_description}
                    className="w-full sm:w-36 h-24 object-cover rounded-md shrink-0 bg-surface-container"
                  />
                ) : null}

                <div className="flex-1 flex flex-col gap-gutter-xs">
                  <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                    <h3 className="font-headline text-title-lg text-on-surface">
                      {String(step.step_number).padStart(2, "0")} · {step.title}
                    </h3>
                    <div className="flex items-center gap-gutter-xs">
                      <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-surface-variant text-on-surface-variant tabular-nums">
                        {formatTimestamp(step.start_timestamp)}–
                        {formatTimestamp(step.end_timestamp)}
                      </span>
                      <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-primary text-on-primary tabular-nums">
                        {formatTimestamp(seekTarget)}
                      </span>
                    </div>
                  </div>
                  <p className="text-body-md text-on-surface">
                    {step.instruction_text}
                  </p>
                  {firstCp && (
                    <p className="text-body-sm italic text-on-surface-variant">
                      Spoken cue: “{firstCp.colloquial_trigger}” ·{" "}
                      <span className="not-italic font-medium">
                        {firstCp.state_description}
                      </span>
                    </p>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Panel 2: Metric Ingredients */}
      {activeTab === "ingredients" && (
        <div
          role="tabpanel"
          className="overflow-x-auto rounded-lg border border-outline-variant bg-surface-container-lowest shadow-sm"
        >
          <table className="w-full text-left border-collapse">
            <thead className="bg-surface-container-low border-b border-outline-variant">
              <tr>
                <th scope="col" className="px-gutter-md py-gutter-sm text-label-md text-on-surface-variant">
                  Ingredient
                </th>
                <th scope="col" className="px-gutter-md py-gutter-sm text-label-md text-on-surface-variant">
                  Hinglish Cue
                </th>
                <th scope="col" className="px-gutter-md py-gutter-sm text-label-md text-on-surface-variant">
                  Metric Estimate
                </th>
                <th scope="col" className="px-gutter-md py-gutter-sm text-label-md text-on-surface-variant">
                  Confidence
                </th>
                <th scope="col" className="px-gutter-md py-gutter-sm text-label-md text-on-surface-variant text-right">
                  Seek
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline-variant">
              {recipe.ingredients.map((ing, idx) => {
                const isAndaaz = ing.confidence_score < 0.7;
                return (
                  <tr
                    key={`${ing.standard_name}-${idx}`}
                    className="hover:bg-surface-container-low transition-colors duration-state-change"
                  >
                    <td className="px-gutter-md py-gutter-sm">
                      <div className="flex items-center gap-gutter-sm">
                        {ing.visual_evidence_frame_url ? (
                          <img
                            src={ing.visual_evidence_frame_url}
                            alt={ing.standard_name}
                            className="w-10 h-8 object-cover rounded-sm shrink-0 bg-surface-container"
                          />
                        ) : null}
                        <span className="text-body-md font-medium text-on-surface capitalize">
                          {ing.standard_name}
                        </span>
                      </div>
                    </td>
                    <td className="px-gutter-md py-gutter-sm text-body-sm italic text-on-surface-variant">
                      “{ing.raw_colloquial_phrase}”
                    </td>
                    <td className="px-gutter-md py-gutter-sm font-mono text-mono-md text-on-surface tabular-nums">
                      {ing.estimated_metric_value} {ing.metric_unit}
                    </td>
                    <td className="px-gutter-md py-gutter-sm">
                      <span
                        className={`font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full ${
                          isAndaaz
                            ? "bg-surface-variant text-on-surface-variant"
                            : "bg-success-container text-on-success-container"
                        }`}
                      >
                        {isAndaaz
                          ? `andaaz (${Math.round(ing.confidence_score * 100)}%)`
                          : `${Math.round(ing.confidence_score * 100)}%`}
                      </span>
                    </td>
                    <td className="px-gutter-md py-gutter-sm text-right">
                      <button
                        type="button"
                        onClick={() => onSeek(ing.source_timestamp_seconds)}
                        className="font-mono text-label-sm text-primary underline tabular-nums cursor-pointer"
                      >
                        {formatTimestamp(ing.source_timestamp_seconds)}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Panel 3: Raw vs. Andaaz Se */}
      {activeTab === "transcript" && (
        <div role="tabpanel" className="flex flex-col gap-gutter-md">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md">
            <article className="bg-surface-container-low border border-outline-variant rounded-lg p-gutter-md flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between">
                <h3 className="font-body text-title-md text-on-surface">
                  Raw Amazon Transcribe
                </h3>
                <span className="font-mono text-label-sm text-on-surface-variant">
                  hi-IN + en-US
                </span>
              </div>
              {job.raw_transcript && job.raw_transcript.length > 0 ? (
                <ul className="flex flex-col gap-gutter-xs text-body-sm text-on-surface-variant">
                  {job.raw_transcript.map((seg, idx) => (
                    <li key={idx} className="leading-relaxed">
                      <button
                        type="button"
                        onClick={() => onSeek(seg.start)}
                        className="font-mono text-label-sm text-primary mr-gutter-xs hover:underline cursor-pointer"
                      >
                        [{formatTimestamp(seg.start)}]
                      </button>
                      <span>{seg.text}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-body-sm text-on-surface-variant">
                  No raw transcript segments recorded.
                </p>
              )}
            </article>

            <article className="bg-surface-container-lowest border border-primary rounded-lg p-gutter-md flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between">
                <h3 className="font-body text-title-md text-primary">
                  Andaaz Se (Nova Pro Grounded)
                </h3>
                <span className="font-mono text-label-sm text-success">
                  METRIC + LAG-SYNCED
                </span>
              </div>
              {recipe.raw_transcript_comparison.length > 0 ? (
                <ul className="flex flex-col gap-gutter-sm text-body-sm text-on-surface">
                  {recipe.raw_transcript_comparison.map((row, idx) => (
                    <li
                      key={idx}
                      className="p-gutter-sm rounded-md bg-surface-container-low flex flex-col gap-gutter-xs"
                    >
                      <div className="flex items-center justify-between">
                        <button
                          type="button"
                          onClick={() => onSeek(row.timestamp_seconds)}
                          className="font-mono text-label-sm text-primary hover:underline cursor-pointer"
                        >
                          [{formatTimestamp(row.timestamp_seconds)}]
                        </button>
                        <span className="text-body-sm italic text-on-surface-variant">
                          “{row.raw_text}”
                        </span>
                      </div>
                      <span className="font-medium text-on-surface">
                        → {row.normalized_instruction}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-body-sm text-on-surface-variant">
                  No comparison entries available.
                </p>
              )}
            </article>
          </div>

          {/* Agent Tool Trace */}
          {job.agent_logs.length > 0 && (
            <article className="bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-md flex flex-col gap-gutter-xs">
              <span className="font-mono text-label-sm text-on-surface-variant">
                STRANDS AGENT TOOL TRACE
              </span>
              <ul className="flex flex-col gap-gutter-xs">
                {job.agent_logs.map((log, idx) => (
                  <li
                    key={idx}
                    className="font-mono text-mono-md text-on-surface flex flex-wrap gap-gutter-sm"
                  >
                    <span className="text-primary">{log.tool}</span>
                    <span className="text-on-surface-variant">{log.detail}</span>
                  </li>
                ))}
              </ul>
            </article>
          )}
        </div>
      )}
    </div>
  );
}
