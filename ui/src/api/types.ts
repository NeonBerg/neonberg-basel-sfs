/**
 * Frontend view of the dashboard API contract (UI handoff from the pipeline team).
 *
 *   POST /api/ask      { question }            -> AskResponse
 *   GET  /api/health                           -> HealthResponse
 *   GET  /api/examples                         -> Example[]
 *   errors: non-200 status with a `detail` field
 *
 * Citation markers in `body` / `answer` (e.g. "[3, 5]") are NOT indexes into `sources`.
 * The UI shows them as written and never maps them to sources itself.
 */

export const LANGUAGES = ["DE", "EN", "FR", "IT"] as const;
export type Language = (typeof LANGUAGES)[number];

export const ANSWER_TYPES = ["answer", "no_answer", "clarify", "not_documented", "out_of_scope"] as const;
export type AnswerType = (typeof ANSWER_TYPES)[number];

export const CONFIDENCES = ["high", "medium", "low"] as const;
export type Confidence = (typeof CONFIDENCES)[number];

export interface Source {
  citation: string;
  file: string;
  /** Physical PDF page; null for sources without pages (spreadsheets, transcripts). */
  page: number | null;
}

export interface Timings {
  total: number;
  rewrite?: number;
  retrieve?: number;
  generate?: number;
  /** Any further stage the backend reports (e.g. a fallback call). */
  [stage: string]: number | undefined;
}

export interface AskRequest {
  question: string;
}

export interface AskResponse {
  question: string;
  language: Language;
  type: AnswerType;
  confidence: Confidence;
  /** Answer text without the sources / confidence footer. Markdown. */
  body: string;
  /** Original answer text including the localized sources and confidence footer. */
  answer: string;
  sources: Source[];
  unsupported_numbers: string[];
  /** Citations of all passages given to the model, in the backend's order. */
  retrieved: string[];
  timings_s: Timings;
  model: string;
  prompt_version: string;
}

export interface HealthResponse {
  ok: boolean;
  retrieval: boolean;
}

export interface Example {
  label: string;
  question: string;
}

/** What the client returns for /api/ask: the parsed response plus client-side facts. */
export interface AskResult {
  response: AskResponse;
  /** Contract deviations that did not prevent display (unknown enum value, missing optional data). */
  warnings: string[];
  /** Wall-clock time measured in the browser, request to parsed response. */
  clientMs: number;
  /** The JSON exactly as received, for the diagnostics view. */
  raw: unknown;
}

export type ApiErrorKind = "http" | "network" | "timeout" | "aborted" | "contract";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status?: number;
  readonly detail: string;

  constructor(kind: ApiErrorKind, detail: string, status?: number) {
    super(status ? `${kind} ${status}: ${detail}` : `${kind}: ${detail}`);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.detail = detail;
  }
}

export interface RequestOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

export interface ApiClient {
  readonly mode: "live" | "mock";
  health(opts?: RequestOptions): Promise<HealthResponse>;
  examples(opts?: RequestOptions): Promise<Example[]>;
  ask(question: string, opts?: RequestOptions): Promise<AskResult>;
}
