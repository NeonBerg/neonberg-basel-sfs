/**
 * Batch result records and exports, in the same shape as the pipeline's batch runner (src/sfs_rag/batch.py):
 *   JSONL: the full /api/ask record per question plus id, started, response_time_s
 *          (a failed question: {question, answer: "ERROR: ...", type: "error", sources: [], confidence: "", timings_s: {}})
 *   Excel: sheet "Answers" with ID, Question, Answer, Sources, Confidence, Type, Response time (s), Started
 */
import { writeXlsx, type Cell } from "./xlsx";

export interface BatchRecord {
  id: string;
  question: string;
  /** Full answer text as returned (with sources and confidence lines), or "ERROR: ..." */
  answer: string;
  type: string;
  confidence: string;
  sources: { citation: string; file?: string; page?: number | null }[];
  timings_s: Record<string, unknown>;
  /** Local start time, YYYY-MM-DDTHH:MM:SS (as batch.py writes it). */
  started: string;
  /** Wall-clock seconds measured in the browser, question sent to answer received. */
  response_time_s: number;
  /** Every other field of the API response, unchanged. */
  [field: string]: unknown;
}

export const EXCEL_HEADER = ["ID", "Question", "Answer", "Sources", "Confidence", "Type", "Response time (s)", "Started"];

export function localTimestamp(d = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

/** Record for a successful answer: the raw API object, unchanged, plus id / started / response_time_s. */
export function answerRecord(raw: unknown, id: string, started: string, seconds: number): BatchRecord {
  const base = typeof raw === "object" && raw !== null ? (raw as Record<string, unknown>) : {};
  return { ...base, id, started, response_time_s: Math.round(seconds * 100) / 100 } as BatchRecord;
}

/** Record for a failed question, as batch.py writes it. */
export function errorRecord(question: string, message: string, id: string, started: string, seconds: number): BatchRecord {
  return {
    question,
    answer: `ERROR: ${message}`,
    type: "error",
    sources: [],
    confidence: "",
    timings_s: {},
    id,
    started,
    response_time_s: Math.round(seconds * 100) / 100,
  };
}

export function toJsonl(records: BatchRecord[]): string {
  return records.map((r) => JSON.stringify(r)).join("\n") + (records.length ? "\n" : "");
}

export function toXlsx(records: BatchRecord[]): Uint8Array {
  const rows: Cell[][] = [EXCEL_HEADER];
  for (const r of records) {
    rows.push([
      r.id,
      r.question,
      r.answer,
      (r.sources ?? []).map((s) => s.citation).join("\n"),
      r.confidence,
      r.type,
      r.response_time_s,
      r.started,
    ]);
  }
  return writeXlsx(rows, "Answers", [10, 48, 90, 48, 12, 15, 17, 20]);
}

export function downloadBlob(data: BlobPart, filename: string, type: string) {
  const url = URL.createObjectURL(new Blob([data], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function exportBaseName(source: string, d = new Date()): string {
  const stem = source.replace(/\.[^.]+$/, "").replace(/[^\w.-]+/g, "_").slice(0, 60) || "questions";
  return `${stem}-${localTimestamp(d).replace(/[-:]/g, "").replace("T", "-")}`;
}
