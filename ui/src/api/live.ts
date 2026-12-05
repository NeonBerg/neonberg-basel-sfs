import { errorDetail, parseAskResponse, parseExamples, parseHealth } from "./parse";
import { ApiError, type ApiClient, type RequestOptions } from "./types";

/** Same-origin API root. FastAPI serves the built UI and the API from one origin; Vite proxies it in dev. */
export const API_ROOT = "/api";

export const TIMEOUTS_MS = {
  health: 10_000,
  examples: 15_000,
  // The reasoning model can take over a minute on a slow gateway; the backend's own LLM timeout is 300 s.
  ask: 300_000,
} as const;

async function request(
  base: string,
  path: string,
  init: RequestInit,
  { signal, timeoutMs }: RequestOptions,
  defaultTimeout: number,
): Promise<unknown> {
  const ctrl = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    ctrl.abort();
  }, timeoutMs ?? defaultTimeout);
  const onAbort = () => ctrl.abort();
  if (signal?.aborted) ctrl.abort();
  signal?.addEventListener("abort", onAbort, { once: true });

  let res: Response;
  try {
    res = await fetch(base + API_ROOT + path, {
      ...init,
      headers: { Accept: "application/json", ...(init.headers ?? {}) },
      signal: ctrl.signal,
    });
  } catch (e) {
    if (timedOut) throw new ApiError("timeout", `no response after ${Math.round((timeoutMs ?? defaultTimeout) / 1000)} s`);
    if (ctrl.signal.aborted) throw new ApiError("aborted", "request cancelled");
    throw new ApiError("network", e instanceof Error ? e.message : String(e));
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", onAbort);
  }

  const text = await res.text();
  let json: unknown = undefined;
  if (text) {
    try {
      json = JSON.parse(text);
    } catch {
      if (res.ok) throw new ApiError("contract", "response is not JSON", res.status);
    }
  }
  if (!res.ok) {
    throw new ApiError("http", errorDetail(json, text.slice(0, 300) || res.statusText || "request failed"), res.status);
  }
  return json;
}

/**
 * Live client. `base` is empty in the browser (same origin); tests and the smoke script pass an absolute
 * origin such as http://localhost:8800.
 */
export function createLiveClient(base = ""): ApiClient {
  const root = base.replace(/\/+$/, "");
  return {
    mode: "live",
    async health(opts = {}) {
      return parseHealth(await request(root, "/health", { method: "GET" }, opts, TIMEOUTS_MS.health));
    },
    async examples(opts = {}) {
      return parseExamples(await request(root, "/examples", { method: "GET" }, opts, TIMEOUTS_MS.examples));
    },
    async ask(question, opts = {}) {
      const q = question.trim();
      if (!q) throw new ApiError("contract", "question is empty");
      const t0 = performance.now();
      const raw = await request(
        root,
        "/ask",
        { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q }) },
        opts,
        TIMEOUTS_MS.ask,
      );
      const { response, warnings } = parseAskResponse(raw);
      return { response, warnings, raw, clientMs: Math.round(performance.now() - t0) };
    },
  };
}
