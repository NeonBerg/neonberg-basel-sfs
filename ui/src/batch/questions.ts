/**
 * Question lists for batch runs, read the same way as the pipeline's batch runner
 * (src/sfs_rag/batch.py, read_questions):
 *   .xlsx  active sheet, header row 1, column "Question" (or Questions/Frage/Fragen), optional "ID"
 *   .jsonl one object per line with "Question"/"question" and optional "ID"/"id"
 *   .txt   one question per line (also used for pasted text)
 * Missing IDs become Q001, Q002, ... numbered by row / line (blank rows and lines still count), as there.
 * These are question lists, not documents for the knowledge base.
 */
import { readXlsxRows, XlsxError } from "./xlsx";

export interface QuestionItem {
  id: string;
  question: string;
}

export interface ParsedQuestions {
  items: QuestionItem[];
  /** Non-fatal notes (e.g. duplicate IDs). */
  warnings: string[];
}

export class QuestionFileError extends Error {}

export const ACCEPTED_EXTENSIONS = [".xlsx", ".jsonl", ".txt"] as const;
export const MAX_FILE_BYTES = 10 * 1024 * 1024;

const autoId = (n: number) => `Q${String(n).padStart(3, "0")}`;

function finish(items: QuestionItem[]): ParsedQuestions {
  if (!items.length) throw new QuestionFileError("no questions found");
  const warnings: string[] = [];
  const seen = new Map<string, number>();
  for (const it of items) seen.set(it.id, (seen.get(it.id) ?? 0) + 1);
  const dups = [...seen].filter(([, c]) => c > 1).map(([id]) => id);
  if (dups.length) warnings.push(`duplicate IDs: ${dups.slice(0, 5).join(", ")}${dups.length > 5 ? ", …" : ""}`);
  return { items, warnings };
}

const lines = (text: string) => text.replace(/^﻿/, "").split(/\r\n|\n|\r/);

/** One question per line; blank lines are skipped but still counted for the automatic IDs. */
export function parseTextQuestions(text: string): ParsedQuestions {
  const items: QuestionItem[] = [];
  lines(text).forEach((l, i) => {
    if (l.trim()) items.push({ id: autoId(i + 1), question: l.trim() });
  });
  return finish(items);
}

export function parseJsonlQuestions(text: string): ParsedQuestions {
  const items: QuestionItem[] = [];
  lines(text).forEach((l, i) => {
    if (!l.trim()) return;
    let r: unknown;
    try {
      r = JSON.parse(l);
    } catch {
      throw new QuestionFileError(`line ${i + 1} is not valid JSON`);
    }
    if (typeof r !== "object" || r === null || Array.isArray(r)) {
      throw new QuestionFileError(`line ${i + 1} is not a JSON object`);
    }
    const o = r as Record<string, unknown>;
    const q = o.Question ?? o.question;
    if (typeof q !== "string" || !q.trim()) {
      throw new QuestionFileError(`line ${i + 1} has no "Question" (or "question") text`);
    }
    const id = o.ID ?? o.id;
    items.push({ id: id !== undefined && id !== null && String(id) !== "" ? String(id) : autoId(i + 1), question: q.trim() });
  });
  return finish(items);
}

const QUESTION_HEADERS = ["question", "questions", "frage", "fragen"];

export function parseXlsxQuestions(data: ArrayBuffer | Uint8Array): ParsedQuestions {
  let rows: string[][];
  try {
    rows = readXlsxRows(data);
  } catch (e) {
    throw new QuestionFileError(e instanceof XlsxError ? e.message : "the Excel file could not be read");
  }
  if (!rows.length) throw new QuestionFileError("the worksheet is empty");
  const head = (rows[0] ?? []).map((c) => String(c ?? "").trim().toLowerCase());
  const qcol = head.findIndex((h) => QUESTION_HEADERS.includes(h));
  if (qcol < 0) {
    throw new QuestionFileError(
      `no "Question" column in the first row (found: ${head.filter(Boolean).slice(0, 6).join(", ") || "nothing"})`,
    );
  }
  const icol = head.indexOf("id");
  const items: QuestionItem[] = [];
  rows.slice(1).forEach((r, i) => {
    const q = String(r?.[qcol] ?? "").trim();
    if (!q) return;
    const id = icol >= 0 ? String(r?.[icol] ?? "").trim() : "";
    items.push({ id: id || autoId(i + 1), question: q });
  });
  return finish(items);
}

export function extensionOf(name: string): string {
  const m = name.toLowerCase().match(/\.[a-z0-9]+$/);
  return m ? m[0] : "";
}

/** Validates and parses an uploaded question file. Throws QuestionFileError with a user-facing message. */
export async function parseQuestionFile(file: File): Promise<ParsedQuestions> {
  const ext = extensionOf(file.name);
  if (!(ACCEPTED_EXTENSIONS as readonly string[]).includes(ext)) {
    throw new QuestionFileError(`unsupported file type "${ext || "none"}": use .xlsx, .jsonl or .txt`);
  }
  if (file.size === 0) throw new QuestionFileError("the file is empty");
  if (file.size > MAX_FILE_BYTES) throw new QuestionFileError("the file is larger than 10 MB");
  if (ext === ".xlsx") return parseXlsxQuestions(await file.arrayBuffer());
  const text = await file.text();
  return ext === ".jsonl" ? parseJsonlQuestions(text) : parseTextQuestions(text);
}
