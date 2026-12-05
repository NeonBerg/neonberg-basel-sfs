import { describe, expect, it } from "vitest";
import { errorDetail, parseAskResponse, parseExamples, parseHealth } from "./parse";
import { ApiError } from "./types";

const valid = {
  question: "q",
  language: "DE",
  type: "answer",
  confidence: "high",
  body: "Body [3, 5]",
  answer: "Body [3, 5]\n\nQuellen: A, p. 1\n\nKI Konfidenz: Hoch",
  sources: [{ citation: "A, p. 1", file: "a.pdf", page: 1 }],
  unsupported_numbers: [],
  retrieved: ["A, p. 1", "B, p. 2"],
  timings_s: { rewrite: 0.5, retrieve: 1, generate: 3, total: 4.5 },
  model: "m",
  prompt_version: "p",
};

describe("parseAskResponse", () => {
  it("accepts a contract response unchanged, citation markers included", () => {
    const { response, warnings } = parseAskResponse(valid);
    expect(warnings).toEqual([]);
    expect(response.body).toBe("Body [3, 5]");
    expect(response.sources[0]).toEqual({ citation: "A, p. 1", file: "a.pdf", page: 1 });
    expect(response.timings_s.total).toBe(4.5);
  });

  it("accepts all five answer types", () => {
    for (const type of ["answer", "no_answer", "clarify", "not_documented", "out_of_scope"]) {
      expect(parseAskResponse({ ...valid, type }).warnings).toEqual([]);
    }
  });

  it("keeps an unknown enum value but warns", () => {
    const { response, warnings } = parseAskResponse({ ...valid, type: "something_new" });
    expect(response.type).toBe("something_new");
    expect(warnings).toEqual(['unexpected type "something_new"']);
  });

  it("falls back to answer when body is missing", () => {
    const { response, warnings } = parseAskResponse({ ...valid, body: undefined });
    expect(response.body).toBe(valid.answer);
    expect(warnings[0]).toContain("body");
  });

  it("accepts null pages and only-total timings (rule routes)", () => {
    const { response, warnings } = parseAskResponse({
      ...valid,
      sources: [{ citation: "X, row 3", file: "x.xlsx", page: null }],
      timings_s: { total: 0.01 },
    });
    expect(warnings).toEqual([]);
    expect(response.sources[0].page).toBeNull();
    expect(response.timings_s.rewrite).toBeUndefined();
  });

  it("stringifies unsupported numbers", () => {
    expect(parseAskResponse({ ...valid, unsupported_numbers: [9.5, "12"] }).response.unsupported_numbers).toEqual([
      "9.5",
      "12",
    ]);
  });

  it("rejects responses without required fields", () => {
    expect(() => parseAskResponse({ ...valid, answer: 3 })).toThrow(ApiError);
    expect(() => parseAskResponse([])).toThrow(ApiError);
    expect(() => parseAskResponse({ ...valid, sources: "none" })).toThrow(ApiError);
  });
});

describe("health / examples / errors", () => {
  it("parses health strictly as booleans", () => {
    expect(parseHealth({ ok: true, retrieval: false })).toEqual({ ok: true, retrieval: false });
    expect(parseHealth({ ok: "yes" })).toEqual({ ok: false, retrieval: false });
  });

  it("parses examples", () => {
    expect(parseExamples([{ label: "L", question: "Q" }])).toEqual([{ label: "L", question: "Q" }]);
    expect(() => parseExamples({})).toThrow(ApiError);
  });

  it("reads FastAPI detail strings and validation lists", () => {
    expect(errorDetail({ detail: "boom" }, "x")).toBe("boom");
    expect(errorDetail({ detail: [{ msg: "a" }, { msg: "b" }] }, "x")).toBe("a; b");
    expect(errorDetail(undefined, "fallback")).toBe("fallback");
  });
});
