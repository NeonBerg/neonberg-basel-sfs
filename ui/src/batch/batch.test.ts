import { describe, expect, it } from "vitest";
import { answerRecord, EXCEL_HEADER, errorRecord, toJsonl, toXlsx } from "./exports";
import { XLSX_NO_QUESTION_B64, XLSX_QUESTIONS_B64 } from "./fixtures.synthetic";
import {
  parseJsonlQuestions,
  parseQuestionFile,
  parseTextQuestions,
  parseXlsxQuestions,
  QuestionFileError,
} from "./questions";
import { readXlsxRows, writeXlsx } from "./xlsx";

const b64 = (s: string) => Uint8Array.from(Buffer.from(s, "base64"));

describe("text / pasted questions", () => {
  it("one per line, blank lines skipped but counted for auto IDs (as batch.py)", () => {
    const { items } = parseTextQuestions("First?\n\n  Second?  \r\nThird?\n");
    expect(items).toEqual([
      { id: "Q001", question: "First?" },
      { id: "Q003", question: "Second?" },
      { id: "Q004", question: "Third?" },
    ]);
  });
  it("rejects empty input", () => {
    expect(() => parseTextQuestions(" \n \n")).toThrow(QuestionFileError);
  });
});

describe("JSONL questions", () => {
  it("reads ID/Question and id/question, auto IDs by line", () => {
    const { items } = parseJsonlQuestions('{"ID":"A1","Question":"q1"}\n\n{"question":"q2"}\n{"id":7,"question":"q3"}\n');
    expect(items).toEqual([
      { id: "A1", question: "q1" },
      { id: "Q003", question: "q2" },
      { id: "7", question: "q3" },
    ]);
  });
  it("names the bad line", () => {
    expect(() => parseJsonlQuestions('{"Question":"ok"}\nnot json')).toThrow(/line 2 is not valid JSON/);
    expect(() => parseJsonlQuestions('{"ID":"x"}')).toThrow(/line 1 has no "Question"/);
    expect(() => parseJsonlQuestions("[1,2]")).toThrow(/not a JSON object/);
  });
  it("warns about duplicate IDs", () => {
    expect(parseJsonlQuestions('{"ID":"A","Question":"1"}\n{"ID":"A","Question":"2"}').warnings[0]).toMatch(/duplicate/);
  });
});

describe("Excel questions (openpyxl-written workbook)", () => {
  it("reads the active sheet, Question + optional ID, auto IDs by row", () => {
    const { items } = parseXlsxQuestions(b64(XLSX_QUESTIONS_B64));
    expect(items).toEqual([
      { id: "SYN-1", question: "Synthetic question about QX-6,1 & ZR-4,8 <lengths>?" },
      { id: "42", question: "Synthetische Frage zur Länge – äöü ß" },
      { id: "Q004", question: "Question without ID" },
    ]);
  });
  it("explains a missing Question column", () => {
    expect(() => parseXlsxQuestions(b64(XLSX_NO_QUESTION_B64))).toThrow(/no "Question" column.*nr, text/);
  });
  it("rejects files that are not workbooks", () => {
    expect(() => parseXlsxQuestions(new TextEncoder().encode("plain text"))).toThrow(/not a valid .xlsx/);
  });
});

describe("file validation", () => {
  const file = (name: string, body: BlobPart) => new File([body], name);
  it("accepts .txt/.jsonl/.xlsx and rejects other types and empty files", async () => {
    expect((await parseQuestionFile(file("q.TXT", "a\nb"))).items).toHaveLength(2);
    expect((await parseQuestionFile(file("q.jsonl", '{"Question":"a"}'))).items).toHaveLength(1);
    expect((await parseQuestionFile(file("q.xlsx", b64(XLSX_QUESTIONS_B64)))).items).toHaveLength(3);
    await expect(parseQuestionFile(file("q.csv", "a"))).rejects.toThrow(/unsupported file type ".csv"/);
    await expect(parseQuestionFile(file("q.txt", ""))).rejects.toThrow(/empty/);
  });
});

describe("exports", () => {
  const raw = {
    question: "q1",
    language: "EN",
    type: "answer",
    confidence: "high",
    body: "b",
    answer: "b\n\nSources: Doc A, p. 2; Doc B, p. 3\n\nAI confidence: High",
    sources: [
      { citation: "Doc A, p. 2", file: "a.pdf", page: 2 },
      { citation: "Doc B, p. 3", file: "b.pdf", page: 3 },
    ],
    unsupported_numbers: [],
    retrieved: ["Doc A, p. 2"],
    timings_s: { total: 4.2 },
    model: "m",
    prompt_version: "p",
  };
  const ok = answerRecord(raw, "ID-1", "2026-12-05T11:00:00", 4.567);
  const bad = errorRecord("q2", "HTTP 500: boom", "ID-2", "2026-12-05T11:00:05", 0.3);

  it("JSONL keeps the full record plus id, started, response_time_s", () => {
    const lines = toJsonl([ok, bad]).trim().split("\n").map((l) => JSON.parse(l));
    expect(lines[0]).toMatchObject({ ...raw, id: "ID-1", started: "2026-12-05T11:00:00", response_time_s: 4.57 });
    expect(lines[1]).toEqual({
      question: "q2",
      answer: "ERROR: HTTP 500: boom",
      type: "error",
      sources: [],
      confidence: "",
      timings_s: {},
      id: "ID-2",
      started: "2026-12-05T11:00:05",
      response_time_s: 0.3,
    });
  });

  it("Excel has batch.py's columns, the full answer and one citation per line", () => {
    const rows = readXlsxRows(toXlsx([ok, bad]));
    expect(rows[0]).toEqual(EXCEL_HEADER);
    expect(rows[1]).toEqual(["ID-1", "q1", raw.answer, "Doc A, p. 2\nDoc B, p. 3", "high", "answer", "4.57", "2026-12-05T11:00:00"]);
    expect(rows[2][2]).toBe("ERROR: HTTP 500: boom");
    expect(rows[2][5]).toBe("error");
  });

  it("writer escapes XML and drops characters XML cannot hold", () => {
    const rows = readXlsxRows(writeXlsx([["a&b <c> \"d\"", "x\u0001y"]]));
    expect(rows[0]).toEqual(['a&b <c> "d"', "xy"]);
  });
});
