import {
  ANSWER_TYPES,
  ApiError,
  CONFIDENCES,
  LANGUAGES,
  type AskResponse,
  type Example,
  type HealthResponse,
  type Source,
  type Timings,
} from "./types";

type Obj = Record<string, unknown>;

const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);

function fail(msg: string): never {
  throw new ApiError("contract", msg);
}

function str(o: Obj, key: string): string {
  const v = o[key];
  if (typeof v !== "string") fail(`field "${key}" must be a string`);
  return v;
}

/** Enum field: an unknown value is shown as-is with a warning instead of hiding the answer. */
function oneOf<T extends string>(o: Obj, key: string, allowed: readonly T[], warnings: string[]): T {
  const v = str(o, key);
  if (!(allowed as readonly string[]).includes(v)) warnings.push(`unexpected ${key} "${v}"`);
  return v as T;
}

function parseSource(v: unknown, i: number): Source {
  if (!isObj(v)) fail(`sources[${i}] must be an object`);
  const page = v.page;
  if (page !== null && page !== undefined && typeof page !== "number") fail(`sources[${i}].page must be a number or null`);
  return { citation: str(v, "citation"), file: str(v, "file"), page: typeof page === "number" ? page : null };
}

function parseTimings(v: unknown, warnings: string[]): Timings {
  if (!isObj(v)) fail(`field "timings_s" must be an object`);
  const out: Timings = { total: NaN };
  for (const [k, t] of Object.entries(v)) {
    if (typeof t === "number" && Number.isFinite(t)) out[k] = t;
  }
  if (!Number.isFinite(out.total)) {
    warnings.push("timings_s.total missing");
  }
  return out;
}

export function parseAskResponse(raw: unknown): { response: AskResponse; warnings: string[] } {
  if (!isObj(raw)) fail("response is not a JSON object");
  const warnings: string[] = [];
  const list = (key: string): unknown[] => {
    const v = raw[key];
    if (v === undefined || v === null) {
      warnings.push(`field "${key}" missing`);
      return [];
    }
    if (!Array.isArray(v)) fail(`field "${key}" must be an array`);
    return v;
  };
  const answer = str(raw, "answer");
  let body: string;
  if (typeof raw.body === "string") {
    body = raw.body;
  } else {
    warnings.push(`field "body" missing: showing "answer" instead`);
    body = answer;
  }
  const response: AskResponse = {
    question: str(raw, "question"),
    language: oneOf(raw, "language", LANGUAGES, warnings),
    type: oneOf(raw, "type", ANSWER_TYPES, warnings),
    confidence: oneOf(raw, "confidence", CONFIDENCES, warnings),
    body,
    answer,
    sources: list("sources").map(parseSource),
    unsupported_numbers: list("unsupported_numbers").map((n) => String(n)),
    retrieved: list("retrieved").map((c, i) => {
      if (typeof c !== "string") fail(`retrieved[${i}] must be a string`);
      return c;
    }),
    timings_s: parseTimings(raw.timings_s ?? {}, warnings),
    model: typeof raw.model === "string" ? raw.model : "",
    prompt_version: typeof raw.prompt_version === "string" ? raw.prompt_version : "",
  };
  return { response, warnings };
}

export function parseHealth(raw: unknown): HealthResponse {
  if (!isObj(raw)) fail("health response is not a JSON object");
  return { ok: raw.ok === true, retrieval: raw.retrieval === true };
}

export function parseExamples(raw: unknown): Example[] {
  if (!Array.isArray(raw)) fail("examples response is not an array");
  return raw.map((e, i) => {
    if (!isObj(e)) fail(`examples[${i}] must be an object`);
    return { label: str(e, "label"), question: str(e, "question") };
  });
}

/** FastAPI errors: {"detail": "text"} or, for validation errors, {"detail": [{"msg": ...}, ...]}. */
export function errorDetail(raw: unknown, fallback: string): string {
  if (!isObj(raw)) return fallback;
  const d = raw.detail;
  if (typeof d === "string" && d.trim()) return d;
  if (Array.isArray(d)) {
    const msgs = d.map((x) => (isObj(x) && typeof x.msg === "string" ? x.msg : JSON.stringify(x)));
    if (msgs.length) return msgs.join("; ");
  }
  if (d !== undefined) return JSON.stringify(d);
  return fallback;
}
