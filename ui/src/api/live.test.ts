import { afterEach, describe, expect, it, vi } from "vitest";
import { createLiveClient } from "./live";
import { ApiError } from "./types";

const okAnswer = {
  question: "q",
  language: "EN",
  type: "answer",
  confidence: "medium",
  body: "b",
  answer: "b\n\nAI confidence: Medium",
  sources: [],
  unsupported_numbers: [],
  retrieved: [],
  timings_s: { total: 1 },
  model: "m",
  prompt_version: "p",
};

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => vi.unstubAllGlobals());

describe("live client", () => {
  it("uses same-origin relative /api paths", async () => {
    const fetch = vi.fn(async (_url: string, _init?: RequestInit) => json(200, { ok: true, retrieval: true }));
    vi.stubGlobal("fetch", fetch);
    await createLiveClient().health();
    expect(fetch.mock.calls[0][0]).toBe("/api/health");
  });

  it("posts the question as JSON to /api/ask", async () => {
    const fetch = vi.fn(async (_url: string, _init?: RequestInit) => json(200, okAnswer));
    vi.stubGlobal("fetch", fetch);
    const r = await createLiveClient().ask("  q  ");
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe("/api/ask");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({ question: "q" });
    expect(r.response.type).toBe("answer");
    expect(r.warnings).toEqual([]);
  });

  it("turns non-200 + detail into an http ApiError", async () => {
    vi.stubGlobal("fetch", async () => json(503, { detail: "retrieval server down" }));
    const err = await createLiveClient().ask("q").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.kind).toBe("http");
    expect(err.status).toBe(503);
    expect(err.detail).toBe("retrieval server down");
  });

  it("reports network failures", async () => {
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("Failed to fetch");
    });
    const err = await createLiveClient().health().catch((e) => e);
    expect(err.kind).toBe("network");
  });

  it("distinguishes timeout from user cancel", async () => {
    vi.stubGlobal(
      "fetch",
      (_url: string, init?: RequestInit) =>
        new Promise((_, reject) =>
          init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))),
        ),
    );
    const timeout = await createLiveClient().ask("q", { timeoutMs: 20 }).catch((e) => e);
    expect(timeout.kind).toBe("timeout");

    const ctrl = new AbortController();
    const p = createLiveClient().ask("q", { signal: ctrl.signal }).catch((e) => e);
    ctrl.abort();
    expect((await p).kind).toBe("aborted");
  });

  it("rejects an empty question without calling the API", async () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    const err = await createLiveClient().ask("   ").catch((e) => e);
    expect(err.kind).toBe("contract");
    expect(fetch).not.toHaveBeenCalled();
  });
});
