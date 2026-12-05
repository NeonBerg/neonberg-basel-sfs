import { describe, expect, it } from "vitest";
import { parseAskResponse } from "@/api/parse";
import { ANSWER_TYPES, LANGUAGES, type AskResponse } from "@/api/types";
import { SCENARIOS, scenarioFor } from "./fixtures";
import { createMockClient } from "./mockClient";

const okResponses: AskResponse[] = SCENARIOS.flatMap((s) => (s.outcome.kind === "ok" ? [s.outcome.response] : []));

describe("synthetic fixtures", () => {
  it("all pass the contract parser without warnings", () => {
    for (const r of okResponses) expect(parseAskResponse(r).warnings).toEqual([]);
  });

  it("cover all answer types, languages and edge cases", () => {
    expect(new Set(okResponses.map((r) => r.type))).toEqual(new Set(ANSWER_TYPES));
    expect(new Set(okResponses.map((r) => r.language))).toEqual(new Set(LANGUAGES));
    expect(okResponses.some((r) => r.unsupported_numbers.length > 0)).toBe(true);
    expect(okResponses.some((r) => r.type === "answer" && r.sources.length === 0)).toBe(true);
    expect(okResponses.some((r) => Object.keys(r.timings_s).length === 1)).toBe(true);
    expect(okResponses.some((r) => r.sources.some((s) => s.page === null))).toBe(true);
    const kinds = SCENARIOS.map((s) => s.outcome.kind);
    expect(kinds).toContain("http");
    expect(kinds).toContain("network");
  });

  it("answer text = body + localized footer", () => {
    for (const r of okResponses) expect(r.answer.startsWith(r.body.trim())).toBe(true);
  });

  it("use only invented identifiers", () => {
    const text = JSON.stringify(SCENARIOS);
    for (const m of text.match(/\b\d{7}\b/g) ?? []) expect(m.startsWith("99")).toBe(true);
    expect(text).not.toMatch(/https?:\/\//);
  });

  it("include citation markers that are not source indexes", () => {
    const it = okResponses.find((r) => r.body.includes("[3, 5]"));
    expect(it).toBeDefined();
    expect(it!.sources.length).toBeLessThan(5);
  });
});

describe("mock client", () => {
  const client = createMockClient({ delayFactor: 0 });

  it("answers fixture questions through the parser", async () => {
    const s = SCENARIOS[0];
    const r = await client.ask(s.question);
    expect(r.response.question).toBe(s.question);
    expect(client.mode).toBe("mock");
  });

  it("simulates backend and network failures", async () => {
    const http = await client.ask("#error").catch((e) => e);
    expect(http.kind).toBe("http");
    expect(http.status).toBe(500);
    const v = await client.ask("#invalid").catch((e) => e);
    expect(v.detail).toContain("Field required");
    const net = await client.ask("#network").catch((e) => e);
    expect(net.kind).toBe("network");
  });

  it("returns a generic synthetic answer for free text", async () => {
    expect(scenarioFor("anything at all").id).toBe("generic");
    expect((await client.ask("anything at all")).response.type).toBe("answer");
  });

  it("serves examples and health", async () => {
    expect((await client.examples()).length).toBe(SCENARIOS.length);
    expect(await client.health()).toEqual({ ok: true, retrieval: true });
  });
});
