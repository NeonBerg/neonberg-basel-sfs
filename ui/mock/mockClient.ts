/**
 * Mock API client for VITE_MOCK=1. Goes through the same parsers as the live client, so fixtures are
 * checked against the contract too.
 *
 * Health can be forced from the page URL: ?mock_health=degraded | down | error
 */
import { errorDetail, parseAskResponse, parseExamples, parseHealth } from "@/api/parse";
import { ApiError, type ApiClient, type RequestOptions } from "@/api/types";
import { MOCK_MARKER, SCENARIOS, scenarioFor } from "./fixtures";

function wait(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new ApiError("aborted", "request cancelled"));
    const t = setTimeout(resolve, ms);
    signal?.addEventListener(
      "abort",
      () => {
        clearTimeout(t);
        reject(new ApiError("aborted", "request cancelled"));
      },
      { once: true },
    );
  });
}

function mockHealthParam(): string | null {
  if (typeof window === "undefined") return null;
  return new URLSearchParams(window.location.search).get("mock_health");
}

export interface MockClientOptions {
  /** Multiplies every simulated delay (0 in unit tests). */
  delayFactor?: number;
}

export function createMockClient({ delayFactor = 1 }: MockClientOptions = {}): ApiClient {
  const delay = (ms: number, opts: RequestOptions) => wait(Math.round(ms * delayFactor), opts.signal);
  return {
    mode: "mock",
    async health(opts = {}) {
      await delay(250, opts);
      const forced = mockHealthParam();
      if (forced === "down") throw new ApiError("network", "Failed to fetch (synthetic)");
      if (forced === "error") throw new ApiError("http", "service unavailable (synthetic)", 503);
      return parseHealth({ ok: true, retrieval: forced !== "degraded", marker: MOCK_MARKER });
    },
    async examples(opts = {}) {
      await delay(300, opts);
      return parseExamples(SCENARIOS.map(({ label, question }) => ({ label, question })));
    },
    async ask(question, opts = {}) {
      const q = question.trim();
      if (!q) throw new ApiError("contract", "question is empty");
      const t0 = performance.now();
      const s = scenarioFor(q);
      await delay(s.delayMs, opts);
      if (s.outcome.kind === "network") throw new ApiError("network", "Failed to fetch (synthetic)");
      if (s.outcome.kind === "http") {
        throw new ApiError("http", errorDetail(s.outcome.body, "request failed"), s.outcome.status);
      }
      const raw = JSON.parse(JSON.stringify(s.outcome.response)) as unknown;
      const { response, warnings } = parseAskResponse(raw);
      return { response, warnings, raw, clientMs: Math.round(performance.now() - t0) };
    },
  };
}
