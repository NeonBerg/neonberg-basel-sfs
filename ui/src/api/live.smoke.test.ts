/**
 * Contract smoke test against a running backend. Skipped unless LIVE_API_URL is set:
 *
 *   npm run smoke                                   # http://localhost:8800
 *   npm run smoke -- http://localhost:8800 "<any question>"   (full end-to-end)
 *
 * The default question hits the backend's price rule (no retrieval, no LLM call), so it also works when the
 * GPU retrieval server is down.
 */
import { describe, expect, it } from "vitest";
import { createLiveClient } from "./live";
import { ANSWER_TYPES } from "./types";

const base = process.env.LIVE_API_URL;
const question = process.env.SMOKE_QUESTION || "What is the price of the price list?";

describe.skipIf(!base)(`live API ${base ?? ""}`, () => {
  const client = createLiveClient(base);

  it("GET /api/health", async () => {
    const h = await client.health();
    console.log("health:", h);
    expect(h.ok).toBe(true);
  });

  it("GET /api/examples", async () => {
    const ex = await client.examples();
    console.log(`examples: ${ex.length}`);
    expect(Array.isArray(ex)).toBe(true);
  });

  it("POST /api/ask", { timeout: 320_000 }, async () => {
    const r = await client.ask(question);
    console.log(
      `ask: type=${r.response.type} lang=${r.response.language} conf=${r.response.confidence} ` +
        `sources=${r.response.sources.length} server=${r.response.timings_s.total}s client=${r.clientMs}ms` +
        (r.warnings.length ? ` warnings=${r.warnings.join("; ")}` : ""),
    );
    expect(ANSWER_TYPES as readonly string[]).toContain(r.response.type);
    expect(r.warnings).toEqual([]);
  });

  it("non-200 errors carry a detail field", async () => {
    const res = await fetch(`${base!.replace(/\/+$/, "")}/api/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    expect(res.ok).toBe(false);
    const body = (await res.json()) as { detail?: unknown };
    expect(body.detail).toBeDefined();
  });
});
