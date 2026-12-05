/**
 * SYNTHETIC fixtures for VITE_MOCK=1 development. Nothing here comes from SFS documents: product codes
 * (QX-…, ZR-…), document titles, file names, page numbers and material numbers (99xxxxx) are invented.
 * MOCK_MARKER lets scripts/check-bundle.mjs prove that none of this reaches the production bundle.
 */
import type { AskResponse, Confidence, Language, Source, Timings } from "@/api/types";

export const MOCK_MARKER = "NEONBERG_SYNTHETIC_MOCK_FIXTURE";

const SOURCES_LABEL: Record<Language, string> = { DE: "Quellen", EN: "Sources", FR: "Sources", IT: "Fonti" };
const CONF_LABEL: Record<Language, string> = {
  DE: "KI Konfidenz",
  EN: "AI confidence",
  FR: "Confiance IA",
  IT: "Confidenza IA",
};
const CONF_VALUE: Record<Language, Record<Confidence, string>> = {
  DE: { high: "Hoch", medium: "Mittel", low: "Niedrig" },
  EN: { high: "High", medium: "Medium", low: "Low" },
  FR: { high: "Élevée", medium: "Moyenne", low: "Faible" },
  IT: { high: "Alta", medium: "Media", low: "Bassa" },
};

const SHEET_QX: Source = {
  citation: "Synthetic Product Sheet QX-6,1 | EN | V0.1, p. 2",
  file: "synthetic/product-sheet-qx-6-1.pdf",
  page: 2,
};
const SHEET_ZR: Source = {
  citation: "Synthetic Product Sheet ZR-4,8 | EN | V0.1, p. 1",
  file: "synthetic/product-sheet-zr-4-8.pdf",
  page: 1,
};
const CATALOGUE_DE: Source = {
  citation: "Synthetischer Katalog 2099 | DE, p. 14",
  file: "synthetic/catalogue-de.pdf",
  page: 14,
};
const PULL_TABLE: Source = {
  citation: "Synthetic pull-out values (xlsx), Sheet1 row 7",
  file: "synthetic/pull-out-values.xlsx",
  page: null,
};
const TRAINING_VIDEO: Source = {
  citation: "Synthetic training video QX (transcript), 00:01:12",
  file: "synthetic/training-video-qx.srt",
  page: null,
};

const RETRIEVED_POOL = [
  SHEET_QX.citation,
  SHEET_ZR.citation,
  CATALOGUE_DE.citation,
  PULL_TABLE.citation,
  TRAINING_VIDEO.citation,
  "Synthetic Technical Bulletin 2098-03 | EN, p. 1",
  "Synthetic Declaration of Performance QX | EN, p. 3",
  "Synthetic Warranty Template | DE, p. 1",
];

function make(
  r: Omit<AskResponse, "answer" | "model" | "prompt_version" | "retrieved" | "timings_s"> & {
    retrieved?: string[];
    timings_s?: Timings;
  },
): AskResponse {
  const footer: string[] = [];
  if (r.sources.length) footer.push(`${SOURCES_LABEL[r.language]}: ${r.sources.map((s) => s.citation).join("; ")}`);
  footer.push(`${CONF_LABEL[r.language]}: ${CONF_VALUE[r.language][r.confidence]}`);
  return {
    ...r,
    answer: [r.body.trim(), ...footer].join("\n\n"),
    retrieved: r.retrieved ?? RETRIEVED_POOL,
    timings_s: r.timings_s ?? { rewrite: 0.61, retrieve: 1.12, generate: 6.84, total: 8.61 },
    model: "mock-synthetic-model",
    prompt_version: "mock-0",
  };
}

export type MockOutcome =
  | { kind: "ok"; response: AskResponse }
  | { kind: "http"; status: number; body: unknown }
  | { kind: "network" };

export interface MockScenario {
  id: string;
  label: string;
  question: string;
  delayMs: number;
  outcome: MockOutcome;
}

export const SCENARIOS: MockScenario[] = [
  {
    id: "answer-en-high",
    label: "EN · answer · high · cited",
    question: "Up to which length is the QX-6,1 available, and what is the material number of the longest one?",
    delayMs: 1400,
    outcome: {
      kind: "ok",
      response: make({
        question: "Up to which length is the QX-6,1 available, and what is the material number of the longest one?",
        language: "EN",
        type: "answer",
        confidence: "high",
        body:
          "The QX-6,1 is available in lengths from 40 mm up to **320 mm** [1]. The longest variant, " +
          "QX-6,1×320, has material number 9900012 and a packing unit of 250 pieces [1, 3].",
        sources: [SHEET_QX, CATALOGUE_DE],
        unsupported_numbers: [],
      }),
    },
  },
  {
    id: "answer-de-table-unsupported",
    label: "DE · answer · medium · table + unsupported number",
    question: "Welche Bohrschrauben ZR-4,8 gibt es für Stahlunterkonstruktionen?",
    delayMs: 1800,
    outcome: {
      kind: "ok",
      response: make({
        question: "Welche Bohrschrauben ZR-4,8 gibt es für Stahlunterkonstruktionen?",
        language: "DE",
        type: "answer",
        confidence: "medium",
        body:
          "Für Stahlunterkonstruktionen sind folgende Varianten dokumentiert [2]:\n\n" +
          "| Variante | Länge | Materialnummer | VE |\n" +
          "|---|---|---|---|\n" +
          "| ZR-4,8×60 | 60 mm | 9900101 | 500 |\n" +
          "| ZR-4,8×80 | 80 mm | 9900102 | 500 |\n" +
          "| ZR-4,8×100 | 100 mm | 9900103 | 250 |\n\n" +
          "Die maximale Klemmdicke beträgt 9,5 mm.",
        sources: [SHEET_ZR, CATALOGUE_DE],
        unsupported_numbers: ["9.5"],
      }),
    },
  },
  {
    id: "answer-it-markers",
    label: "IT · answer · high · markers ≠ source indexes",
    question: "Di che materiale è la vite QX-6,1?",
    delayMs: 1200,
    outcome: {
      kind: "ok",
      response: make({
        question: "Di che materiale è la vite QX-6,1?",
        language: "IT",
        type: "answer",
        confidence: "high",
        body:
          "La vite QX-6,1 è in acciaio inossidabile austenitico [3, 5].\n\n" +
          "- Rivestimento: nessuno [3]\n- Punta: autoperforante [5]",
        sources: [SHEET_QX, TRAINING_VIDEO],
        unsupported_numbers: [],
      }),
    },
  },
  {
    id: "answer-fr-low-nosources",
    label: "FR · answer · low · no sources + unsupported",
    question: "Quelle est la valeur d'arrachement de la QX-6,1 sur une membrane de 1,8 mm ?",
    delayMs: 1600,
    outcome: {
      kind: "ok",
      response: make({
        question: "Quelle est la valeur d'arrachement de la QX-6,1 sur une membrane de 1,8 mm ?",
        language: "FR",
        type: "answer",
        confidence: "low",
        body: "La valeur d'arrachement indiquée est d'environ 1,2 kN pour une membrane de 1,8 mm.",
        sources: [],
        unsupported_numbers: ["1.2"],
      }),
    },
  },
  {
    id: "clarify-it",
    label: "IT · clarify · medium",
    question: "Qual è il numero di materiale della vite?",
    delayMs: 1300,
    outcome: {
      kind: "ok",
      response: make({
        question: "Qual è il numero di materiale della vite?",
        language: "IT",
        type: "clarify",
        confidence: "medium",
        body:
          "Quale vite intende esattamente? Indichi il codice prodotto e la lunghezza (ad es. QX-6,1×120), " +
          "così posso indicare il numero di materiale corretto.",
        sources: [],
        unsupported_numbers: [],
      }),
    },
  },
  {
    id: "not-documented-de",
    label: "DE · not_documented · high · rule route",
    question: "Was kostet die QX-6,1×120?",
    delayMs: 300,
    outcome: {
      kind: "ok",
      response: make({
        question: "Was kostet die QX-6,1×120?",
        language: "DE",
        type: "not_documented",
        confidence: "high",
        body: "Preise sind in den (synthetischen) technischen Unterlagen nicht enthalten. Bitte wenden Sie sich an den Verkauf.",
        sources: [],
        unsupported_numbers: [],
        retrieved: [],
        timings_s: { total: 0.004 },
      }),
    },
  },
  {
    id: "out-of-scope-fr",
    label: "FR · out_of_scope · high",
    question: "Pouvez-vous calculer la charge de vent pour mon bâtiment de 30 m ?",
    delayMs: 300,
    outcome: {
      kind: "ok",
      response: make({
        question: "Pouvez-vous calculer la charge de vent pour mon bâtiment de 30 m ?",
        language: "FR",
        type: "out_of_scope",
        confidence: "high",
        body:
          "Le dimensionnement au vent d'un bâtiment donné ne fait pas partie de la documentation produit " +
          "(synthétique) et ne peut pas être calculé ici.",
        sources: [],
        unsupported_numbers: [],
        retrieved: [],
        timings_s: { total: 0.003 },
      }),
    },
  },
  {
    id: "no-answer-en",
    label: "EN · no_answer · medium · retrieved but not cited",
    question: "Which colour options exist for the ZR-4,8 head?",
    delayMs: 1500,
    outcome: {
      kind: "ok",
      response: make({
        question: "Which colour options exist for the ZR-4,8 head?",
        language: "EN",
        type: "no_answer",
        confidence: "medium",
        body:
          "Colour options for the ZR-4,8 head are not documented in the (synthetic) documents available to me. " +
          "Please contact technical support.",
        sources: [],
        unsupported_numbers: [],
      }),
    },
  },
  {
    id: "slow-en",
    label: "EN · slow answer (12 s) · loading state",
    question: "Explain the installation sequence for the QX-6,1 step by step.",
    delayMs: 12_000,
    outcome: {
      kind: "ok",
      response: make({
        question: "Explain the installation sequence for the QX-6,1 step by step.",
        language: "EN",
        type: "answer",
        confidence: "medium",
        body:
          "1. Pre-drill only if the substrate requires it [2].\n2. Set the QX-6,1 with a depth stop [2].\n" +
          "3. Check the seating of the plate visually [4].",
        sources: [SHEET_QX, TRAINING_VIDEO],
        unsupported_numbers: [],
        timings_s: { rewrite: 0.7, retrieve: 1.3, generate: 9.6, fallback: 0.0, total: 11.95 },
      }),
    },
  },
  {
    id: "error-500",
    label: "Backend error 500",
    question: "#error Trigger a backend failure",
    delayMs: 700,
    outcome: { kind: "http", status: 500, body: { detail: "RuntimeError: retrieval server unreachable (synthetic)" } },
  },
  {
    id: "error-422",
    label: "Validation error 422",
    question: "#invalid Trigger a validation error",
    delayMs: 200,
    outcome: {
      kind: "http",
      status: 422,
      body: { detail: [{ loc: ["body", "question"], msg: "Field required (synthetic)", type: "missing" }] },
    },
  },
  {
    id: "network",
    label: "Network failure",
    question: "#network Simulate a lost connection",
    delayMs: 500,
    outcome: { kind: "network" },
  },
];

/** Picks a scenario by exact question, then by "#keyword" (e.g. "#error"), else a generic synthetic answer. */
export function scenarioFor(question: string): MockScenario {
  const q = question.trim();
  const exact = SCENARIOS.find((s) => s.question === q);
  if (exact) return exact;
  const tag = q.match(/#(\w+)/)?.[1]?.toLowerCase();
  const byTag: Record<string, string> = {
    error: "error-500",
    invalid: "error-422",
    network: "network",
    slow: "slow-en",
    clarify: "clarify-it",
    price: "not-documented-de",
    scope: "out-of-scope-fr",
    none: "no-answer-en",
    low: "answer-fr-low-nosources",
    table: "answer-de-table-unsupported",
  };
  if (tag && byTag[tag]) return SCENARIOS.find((s) => s.id === byTag[tag])!;
  return {
    id: "generic",
    label: "generic synthetic answer",
    question: q,
    delayMs: 1200,
    outcome: {
      kind: "ok",
      response: make({
        question: q,
        language: "EN",
        type: "answer",
        confidence: "medium",
        body: `Synthetic mock answer to: "${q}". No real documents are used in mock mode [1].`,
        sources: [SHEET_QX],
        unsupported_numbers: [],
      }),
    },
  };
}
