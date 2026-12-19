export type JobStatus =
  | "QUEUED"
  | "TRANSCRIBING"
  | "ANALYZING_VIDEO"
  | "COMPLETED"
  | "FAILED";

export type Envelope<T> =
  | { status: true; statusCode: number; data: T }
  | {
      status: false;
      statusCode: number;
      message: string;
      error: { code: string; details?: Record<string, unknown> };
    };

export interface HealthResponse {
  ok: boolean;
  version: string;
  use_stubs: boolean;
}

export interface PresignResponse {
  job_id: string;
  s3_key: string;
  upload_url: string;
  method: "PUT";
  headers: Record<string, string>;
  expires_in: number;
}

export interface ProcessResponse {
  job_id: string;
  status: JobStatus;
  progress: number;
}

export interface Ingredient {
  raw_colloquial_phrase: string;
  standard_name: string;
  estimated_metric_value: number;
  metric_unit: string;
  confidence_score: number;
  source_timestamp_seconds: number;
  visual_evidence_frame_key: string;
  visual_evidence_frame_url?: string;
}

export interface Checkpoint {
  timestamp_seconds: number;
  state_description: string;
  colloquial_trigger: string;
  frame_key: string;
  frame_url?: string;
}

export interface RecipeStep {
  step_number: number;
  title: string;
  instruction_text: string;
  start_timestamp: number;
  end_timestamp: number;
  checkpoints: Checkpoint[];
}

export interface AndaazRecipe {
  recipe_title: string;
  cuisine_region: string;
  servings: number;
  prep_time_minutes: number;
  cook_time_minutes: number;
  ingredients: Ingredient[];
  steps: RecipeStep[];
  raw_transcript_comparison: {
    timestamp_seconds: number;
    raw_text: string;
    normalized_instruction: string;
  }[];
}

export interface JobDocument {
  job_id: string;
  s3_key?: string | null;
  status: JobStatus;
  progress: number;
  stage_logs: { status: JobStatus; at: string; message: string }[];
  recipe: AndaazRecipe | null;
  raw_transcript: { start: number; end: number; text: string }[] | null;
  agent_logs: { at: string; tool: string; detail: string }[];
  error: { code: string; message: string } | null;
  video_url?: string;
  created_at: string;
  updated_at: string;
}

export interface SampleJob {
  job_id: string;
  title: string;
  description: string;
  duration_seconds: number;
  language: string;
  thumbnail_url: string;
  status: JobStatus;
}

export interface AskResponse {
  answer: string;
  citations: { timestamp_seconds: number; frame_url: string; quote: string }[];
}

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly statusCode: number,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
    cache: "no-store",
  });
  const body: Envelope<T> = await response.json();
  if (!body.status) {
    throw new ApiError(body.error.code, body.message, body.statusCode);
  }
  return body.data;
}

export function getHealth(): Promise<HealthResponse> {
  return api<HealthResponse>("/health");
}

export function getSamples(): Promise<SampleJob[]> {
  return api<SampleJob[]>("/api/samples");
}

export function presignUpload(payload: {
  filename: string;
  content_type: string;
  size_bytes: number;
}): Promise<PresignResponse> {
  return api<PresignResponse>("/api/uploads/presign", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function startJobProcess(jobId: string): Promise<ProcessResponse> {
  return api<ProcessResponse>(`/api/jobs/${encodeURIComponent(jobId)}/process`, {
    method: "POST",
  });
}

export function getJob(jobId: string): Promise<JobDocument> {
  return api<JobDocument>(`/api/jobs/${encodeURIComponent(jobId)}`);
}

export function askRecipe(jobId: string, question: string): Promise<AskResponse> {
  return api<AskResponse>(`/api/recipes/${encodeURIComponent(jobId)}/ask`, {
    method: "POST",
    body: JSON.stringify({ question }),
  });
}

export function uploadFileDirect(
  uploadUrl: string,
  file: File,
  headers: Record<string, string>,
  onProgress?: (percent: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", uploadUrl, true);
    for (const [key, value] of Object.entries(headers)) {
      xhr.setRequestHeader(key, value);
    }
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(100);
        resolve();
      } else {
        reject(new Error(`Upload failed with HTTP ${xhr.status}`));
      }
    };
    xhr.onerror = () => {
      reject(new Error("Network error while uploading video."));
    };
    xhr.send(file);
  });
}

export function formatTimestamp(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}
