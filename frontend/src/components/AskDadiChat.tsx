"use client";

import { useState } from "react";
import { ApiError, askRecipe, formatTimestamp, type AskResponse } from "@/lib/api";

interface AskDadiChatProps {
  jobId: string;
  onSeek: (sec: number) => void;
}

interface ThreadItem {
  question: string;
  response?: AskResponse;
  error?: string;
}

export function AskDadiChat({ jobId, onSeek }: AskDadiChatProps) {
  const [question, setQuestion] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [thread, setThread] = useState<ThreadItem[]>([]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || submitting) return;

    setSubmitting(true);
    setQuestion("");

    try {
      const response = await askRecipe(jobId, trimmed);
      setThread((prev) => [...prev, { question: trimmed, response }]);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? `${err.code}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Could not reach Q&A endpoint.";
      setThread((prev) => [...prev, { question: trimmed, error: msg }]);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <article className="bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-md shadow-sm flex flex-col gap-gutter-md no-print">
      <header className="flex items-center justify-between gap-gutter-sm">
        <div className="flex items-center gap-gutter-sm">
          <span className="material-symbols-outlined text-title-lg text-primary" aria-hidden="true">
            chat
          </span>
          <h2 className="font-headline text-title-lg text-on-surface">
            Ask Dadi’s Video
          </h2>
        </div>
        <span className="font-mono text-label-sm text-on-surface-variant">
          POST /api/recipes/&#123;id&#125;/ask
        </span>
      </header>

      <div className="flex flex-col gap-gutter-sm max-h-60 overflow-y-auto">
        {thread.length === 0 ? (
          <p className="text-body-sm text-on-surface-variant">
            Ask a question grounded in this recipe’s frames and transcript (e.g., “Should I add milk now?”).
          </p>
        ) : (
          thread.map((item, idx) => (
            <div
              key={idx}
              className="p-gutter-sm rounded-md bg-surface-container-low flex flex-col gap-gutter-xs"
            >
              <span className="text-label-md text-on-surface">
                Q: {item.question}
              </span>
              {item.error ? (
                <p className="text-body-sm text-error">{item.error}</p>
              ) : item.response ? (
                <>
                  <p className="text-body-sm text-on-surface-variant">
                    {item.response.answer}
                  </p>
                  {item.response.citations.length > 0 && (
                    <div className="flex flex-wrap gap-gutter-xs pt-gutter-xs">
                      {item.response.citations.map((cit, cIdx) => (
                        <button
                          key={cIdx}
                          type="button"
                          onClick={() => onSeek(cit.timestamp_seconds)}
                          className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-surface-container-lowest border border-outline-variant font-mono text-label-sm text-primary hover:border-primary cursor-pointer"
                        >
                          <span>{formatTimestamp(cit.timestamp_seconds)}</span>
                          <span className="text-on-surface-variant font-body italic truncate max-w-[180px]">
                            “{cit.quote}”
                          </span>
                        </button>
                      ))}
                    </div>
                  )}
                </>
              ) : null}
            </div>
          ))
        )}
      </div>

      <form onSubmit={handleSubmit} className="flex items-center gap-gutter-sm">
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          disabled={submitting}
          placeholder="Ask about heat, swaps, or texture..."
          className="flex-1 rounded-full border border-outline-variant bg-surface-container-low px-gutter-md py-gutter-xs text-body-md text-on-surface focus:outline-none focus:border-primary"
        />
        <button
          type="submit"
          disabled={submitting || !question.trim()}
          className="inline-flex items-center justify-center px-gutter-md py-gutter-xs rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container disabled:opacity-50 transition-colors duration-state-change cursor-pointer"
        >
          <span>{submitting ? "..." : "Ask"}</span>
        </button>
      </form>
    </article>
  );
}
