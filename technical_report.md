# Technical report — NeonBerg SFS Product Knowledge Assistant, NeonBerg

- **Challenge partner:** SFS
- **Challenge:** SFS Product Knowledge Assistant - Trusted answers from technical product documentation
- **Event:** On-site Basel
- **Team:** NeonBerg — Nitish, Sid, Kushal
- **Demo:** `link to video`

Supplementary documentation: the full technical report with all evidence, commits and experiment files is in
[`docs/TECHNICAL_REPORT.md`](docs/TECHNICAL_REPORT.md). Pipeline details: [`docs/PIPELINE.md`](docs/PIPELINE.md).
Measured results: [`docs/PROJECT_SUMMARY.md`](docs/PROJECT_SUMMARY.md).

## 1. Summary

**Problem.** SFS has 819 files of flat-roof fastening documentation:

- catalogues, product sheets, Declarations of Performance (DoPs), technical bulletins, warranties and manuals;
- in PDF, Word, Excel and PowerPoint, plus transcripts and images.

Staff and customers ask in German, English, French or Italian for exact facts: material numbers, lengths, materials,
pull-through values and compatibility. Most of these facts sit in tables, and most product sheets exist only in
English. A wrong number is worse than no answer. SFS scores answer correctness, source accuracy (document + page),
handling of uncertainty and response time. SFS's guidance was *"simple, cited and honest beats fancy"*.

**Objectives.**

1. Exact facts from tables.
2. Every fact cited as document + physical page.
3. Four answer types: *answer*, *not documented*, *out of scope*, *clarify*.
4. Answer in the user's language.
5. Sovereign deployment on Apertus.
6. Usable by SFS staff, including batch runs.

**Solution.**

- **Retrieval-augmented generation over two independently extracted corpora.**
  - Sid's structured corpus is the index base.
  - Kushal's verified corpus adds cell verification and OCR recovery.
- **Hybrid multilingual retrieval** (Nitish). An 8B embedder, a code-aware BM25 and exact lookup, fused and then
  reranked.
- **Answer step.** **Apertus v1.5 70B** writes answers from numbered sources only, with a REASONING / ANSWER output
  format. Code then:
  - maps `[n]` to the SFS citation format;
  - checks every number against the cited pages;
  - computes the confidence level by rule.
- **Dashboard.** A React dashboard served by the FastAPI backend, for single questions and batch upload
  (.xlsx / .jsonl / .txt) with Excel and JSONL export.

**Key achievements (all measured; details in Sections 3–6).**

| Result | Value |
|---|---|
| Official test set (5 questions, never tuned on): answer type correct | **5/5** (facts: 4 partially correct, 1 wrong) |
| Generated multilingual held-out set (143 questions): answer type correct | 119/143 (70B) → **135/143** (70B reasoning + output format) |
| Cross-language retrieval, top-5 hit (382 generated questions) | **0.93**: DE 0.95 · EN 0.93 · FR 0.91 · IT 0.91 |
| Median response time (143 questions) | 3.0 s (70B) · 8.7 s (reasoning, 8 in parallel) |
| Corpus | 620 unique PDFs, 8,258 pages; 10,012 index records; 947 tables rebuilt; 836 pages recovered by OCR |
| Determinism | Exact retrieval; temperature 0 and a fixed seed; LLM responses cached by request hash |

<div style="page-break-before: always"></div>

## 2. Architecture

```
 ┌──────────────────────────── OFFLINE: knowledge-base build ─────────────────────────────┐
 │  SFS dataset: 819 files, kept local, never committed                                    │
 │   ├─ Sid: sfs-corpus extractor ───────▶ 19,192 chunks · 374 product variants ·          │
 │   │                                      51 materials · 119 pull-through tests          │
 │   └─ Kushal: shared PDF engine ───────▶ verified-corpus: 32,937 chunks (21,765 verified)│
 │      pypdfium2 + pdfplumber + verify     + 840 OCR chunks (Tesseract), all "unverified" │
 │                       │                                                                 │
 │  Nitish: build_records ┴▶ 10,012 records: language filter, dedup, superseded flags,     │
 │      SFS citations, Docling tables (947), material lists                                │
 │      ─▶ Qwen3-Embedding-8B on 1× A100 (6.5 min) ─▶ 164 MB NumPy matrix (no vector DB)   │
 └─────────────────────────────────────────────────────────────────────────────────────────┘
 ┌───────────────────────────────── ONLINE: answering ────────────────────────────────────┐
 │  Browser ─▶ React dashboard (ui/dist) ─▶ FastAPI sfs_rag.app :8800 (login node)          │
 │   POST /api/ask                                                                         │
 │    1 language detection (lingua: DE/EN/FR/IT)                                           │
 │    2 rule routes: price → not documented; building wind load → out of scope            │
 │    3 Apertus 8B query rewrite → EN + DE + product terms                    (+0.6 s)    │
 │    4 POST /search ──────────────▶ GPU node, no internet: sfs_rag.server                 │
 │                                   dense (cosine, ~30 ms) + BM25 + exact lookup          │
 │                                   → RRF fusion → Qwen3-Reranker-0.6B → top 60           │
 │    5 group by page; whole page (≤4k chars) or whole table (≤6k chars) as context        │
 │    6 Apertus 70B thinking (CSCS/Keera gateway): REASONING / ANSWER / TYPE, temp 0, seed │
 │      fallback: plain 70B if reasoning runs away or leaks into the answer                │
 │    7 code: [n] → "Product Sheet X | EN | V3.01, p. 2"; number check; confidence rule     │
 │   ◀─ {type, confidence, body, answer, sources[], unsupported_numbers, retrieved[],       │
 │       timings_s, model}                                                                 │
 └─────────────────────────────────────────────────────────────────────────────────────────┘
```

**Where each part runs.**

- On Cineca Leonardo, GPU nodes have no internet access and login nodes stop processes after 600 s of CPU time.
- So retrieval runs as an HTTP service on a GPU node, and the Apertus calls and the web app run on the login node.
  Users reach the app through an SSH tunnel.
- On a single machine with a GPU and network access, `Assistant()` calls the retriever in-process.

**Target architecture.** The system is designed for **(a) on-premise** deployment:

- Every component except the LLM is open-weight or open-source and runs on one GPU server.
- The vectors are a plain NumPy matrix and can be moved to pgvector or Databricks Vector Search unchanged.
- The prototype calls Apertus through the Swiss CSCS/Keera gateway. With self-hosted Apertus weights, **(b) an
  air-gapped setup** needs no runtime network access. *We have not tested this.*

| | Build time | Runtime |
|---|---|---|
| Needs internet | Python and npm packages; Hugging Face model downloads; corpus fetch from Git | Only the Apertus gateway (removable by self-hosting) |
| External dependencies | Docling, Tesseract 5.4, Qwen3 models, Node.js (UI build only) | None besides the Apertus endpoint; no CDN, cloud database or telemetry |

**Workflow.** Five steps with fixed hand-offs between team members:

1. Investigation.
2. Output contract (11 mandatory chunk keys).
3. Two extractors in parallel.
4. `build_records` (pinned corpus commits).
5. Embedding, then evaluation, then freeze (tag `freeze-v5`).

The dashboard reads the API contract in `docs/UI_HANDOFF.md`.

<div style="page-break-before: always"></div>

## 3. Data, extraction and experiments

**Dataset.** Measured by Kushal's aggregate-only investigation scripts.

- 819 files, 1.34 GB: 621 PDF, 144 JPG, 10 xlsx, 10 docx, 6 pptx, 28 txt/srt.
- **620 unique PDFs, 8,258 pages:**
  - 7,904 pages with a text layer;
  - 215 scanned pages;
  - 81 pages with images plus a text layer;
  - 14 pages with garbled font encoding.
- About **740 further pages have text only in the header**: their content is drawn as vector paths.
- The team plan inferred document types from anonymised IDs. Nitish's review found **6 of the 15 categories were
  wrong**; product sheets, the most valuable source, had been labelled as DoPs.
- Licence: SFS documents for Hack Apertus use only. Organisers approved publishing the extracted JSON/JSONL; the raw
  documents and embeddings are not committed.

| Pipeline (owner) | Output | Strengths | Weaknesses found |
|---|---|---|---|
| `sfs-corpus` (Sid) | 819 docs, 19,192 chunks, 374 variants, 51 materials, 119 tests | Product tags on 45% of chunks; correct merged cells; clean titles | Language missing on 79%; 5,706 duplicate texts; only 236 OCR chunks |
| `verified-corpus` (Kushal) | v2: 32,937 chunks, 21,765 verified, 5,521 tables v1 | Cell-level verification against an independent pdfium read; header gate; provenance + status | v1: products empty on 99.5%; 12% of records exceed the embedder's 1,024-token limit |
| `build_records` + Docling (Nitish) | 10,012 records, 947 rebuilt tables | Row records with headers; cross-catalogue dedup; superseded flags | 70 image-only files not indexed |

**Main problems and how they were solved:**

| Problem | Root cause | Solution | Result |
|---|---|---|---|
| Pass 2 PDF scan hung at ~60 docs | `ProcessPoolExecutor(max_tasks_per_child)` deadlock on Windows / Python 3.12 | Checkpointed JSONL + stall watchdog | Full corpus scanned |
| Text only in headers | Content drawn as vector paths | Local Tesseract OCR, kept unverified, ranked ×0.8 | 836 pages, 840 chunks; failed pages 229 → 103 |
| Scrambled table cells | pdfplumber sorts characters by position | pdfium reading order + strict cell check (v2) | 6,522 cells in 1,601 tables corrected |
| Article numbers lost near tables | Line consumption by table area | Whole-word consumption | 371 → 374/374 |
| Oversized chunks | No size budget for captions and headers | Row splitting with repeated headers | max 16,083 → 768 estimated tokens |
| Flattened tables at answer time | Plain-text extraction | Docling TableFormer, cell text from the PDF text layer (no generation) | Development questions FS-006 and FS-009 fixed |
| Old drafts quoted | Superseded documents in corpus | Flag, label "OLDER DOCUMENT", rank ×0.7 | Development question FS-032 fixed |

**Approaches tested and dropped:**

- **Local VLM** (Qwen2.5-VL-7B, quantised): failed a rotated combination-table test.
- **Apertus vision captions:** invented table numbers.
- **Region OCR on 16 hard pages:** recovered 0 of 16 missing facts.
- **Kushal's verified corpus as the index base** (local 0.6B test, 17 development questions):

| Run | hit@1 / 3 / 5 / 10 | MRR | Pages with key facts in top 5 |
|---|---|---|---|
| E1: Sid's records (baseline) | 6 / 6 / 7 / 8 | 0.375 | 10/16 |
| E2: verified corpus only | 4 / 5 / 6 / 7 | 0.286 | 8/16 |

  Two causes explain the gap:
  - The exact lookup cut each product's list to 200 records in ID order *before* sorting. A local fix moved one
    question from rank 9 to 2, but we have not confirmed it was adopted.
  - The chunk size was estimated as characters / 4, so 12% of records exceed the embedder's 1,024-token limit.

**Decision:** Sid's corpus is the index base, and Kushal's OCR is added on top (715 of 840 chunks kept after junk
filtering).

<div style="page-break-before: always"></div>

## 4. Knowledge base, retrieval and the use of Apertus

**Knowledge-base contract** (`kb_output_schema.md` v1.1, agreed 4 Dec).

- Every chunk has 11 mandatory keys: id, document, physical page, text, language, category, products, content type,
  verification status, provenance and locator.
- Two separate axes: **verification status** (verified / unverified / failed) and **provenance** (extracted /
  derived / inferred / generated).
- Unverified text never supports a confident number.
- A manual correction never promotes the original table; an overlay marks it superseded.
- Physical PDF pages are cited, matching the gold answers.

**Index records.** Built from Sid's chunks, which are 1,500 characters or less.

- Removed: 906 chunks of fewer than 40 characters; 6,756 chunks not in DE/EN/FR/IT (mostly DoP translations);
  2,262 exact duplicates.
- Added: 715 OCR chunks; table rows; whole tables; material lists.
- **Result: 10,012 records.** By language: EN 5,626 · DE 2,147 · IT 981 · FR 572.

**Retrieval** (`src/sfs_rag/retrieve.py`).

- **Dense:** Qwen3-Embedding-8B (4,096 dimensions), exact cosine search.
- **BM25:** keeps product codes whole and normalises `,`→`.` and `×`→`x`.
- **Exact lookup:** by 7-digit material number or product code.
- **Fusion:** Reciprocal Rank Fusion (dense 1.0, BM25 1.0, exact 0.7), then Qwen3-Reranker-0.6B.
- We chose the 8B embedder over 0.6B for cross-lingual queries (DE/FR/IT questions against EN sheets).
- We added no translation layer: it would corrupt codes, and citations need the original documents.

| Setup (17 development questions, before the table rebuild) | hit@1 | hit@3 | hit@5 | hit@10 | MRR | Latency |
|---|---|---|---|---|---|---|
| Hybrid | 5 | 6 | 6 | 8 | 0.333 | 30 ms |
| + Apertus 8B rewrite | 4 | 7 | 8 | 9 | 0.315 | +0.6 s |
| + Apertus 70B rewrite | 4 | 8 | 8 | 9 | 0.350 | +~15 s |
| + reranker (default since 5 Dec) | 3 | 7 | 8 | 10 | 0.304 | ~1 s |

**Cross-language retrieval** (382 generated questions, top-5 hit, improvement rounds v1 → 3):

- 0.92 → 0.89 → 0.91 → **0.93** (top-10: 0.98).
- Material lists: 0/16 → 11/16.
- *Caveat:* train and test were measured together, so the test split is not fully held out for retrieval.

**Use of Apertus.**

- **Model and access:** Apertus v1.5 through the OpenAI-compatible CSCS/Keera gateway (`LLM_NAME`, `LLM_BASE_URL`,
  `LLM_API_KEY`).
- **Uses:** inference only.
  - `apertus-v1-5-8b` rewrites queries.
  - `apertus-v1-5-70b-thinking` writes answers; this has been the default since 5 Dec.
  - `apertus-v1-5-70b` restores the frozen version.
- **Measured gateway latency:** 8B 0.7 s, 70B 3.7 s per short answer.
- **No fine-tuning:** 20 Q&A pairs are too few, a fine-tuned model cannot be served through the gateway, and our
  errors were in retrieval, not generation.
- **Reasoning model findings:**
  - It reasons only when told to.
  - With our long prompt it wrote its reasoning as plain English text, which gave 82 of 143 answers in the wrong
    language.
  - Fix: a fixed `REASONING:` (≤ 10 lines) / `ANSWER:` / TYPE format. Code keeps only the answer; the reasoning is
    stored for audit.
  - Runaway reasoning (4 of 147 replies) is answered again by the plain 70B model. This fallback was added after the
    measured run.

**Answer verification and trust.**

1. Citations are built by code from `[n]` markers, never written by the model.
2. Every number in the answer is checked against the cited pages; numbers not found are returned as
   `unsupported_numbers`.
3. Confidence is computed, not asked from the model:
   - **high:** cited, every number found, no OCR or superseded source;
   - **low:** no citation, or an unsupported number.
4. Rule routes handle prices and building wind-load design in four languages.
5. Responses are deterministic: temperature 0, seed 42, cache keyed by a hash of the request.

*Known gap:* the confidence can be "high" when the cited table row is the wrong one.

<div style="page-break-before: always"></div>

## 5. Dashboard and evaluation

**Dashboard** (Kushal; `ui/`, commits `372562a`, `043dabc`, `6880919`; integrated in Nitish's `c54ab11`).

- **Stack:** React 19, Vite 8, TypeScript, Tailwind 4, shadcn/radix, motion, react-markdown with GFM tables, fflate
  for xlsx files. Fonts are self-hosted.
- **Build and serving:**
  - `ui/dist` is committed because Leonardo has no Node.js.
  - FastAPI serves it at `/` on port 8800, with relative `/api` paths.
  - The bundle has no CDN links, no hardcoded external URLs and no credentials.

| Feature | Behaviour |
|---|---|
| Single question | Composer with Enter to send, Shift+Enter for a new line, Esc to cancel. Animated loader showing real elapsed time and a stop button; no fake progress or reasoning. After an error the question is restored; after a clarify answer the input gets focus |
| Batch questions | Paste a list, or upload .xlsx (`Question`/`Frage` column + optional ID, as in `sfs_rag.batch`), .jsonl or .txt (10 MB limit; errors give line numbers; duplicate-ID warnings) |
| Batch processing | Sequential over `POST /api/ask` (the API has no batch endpoint); never overlaps a single question; progress bar; "stop after current question"; expandable results table |
| Export | Excel sheet "Answers": ID, Question, Answer, Sources, Confidence, Type, Response time, Started (same columns as `batch.py`); JSONL with the full response |
| Answer display | **Answer first, sources below** (`6880919`), so users read the answer, its type and confidence before checking evidence. Also shown: type notice, confidence badge, language, unsupported-number warning, source cards (citation, file, page, copy button), searched pages, timings and model, recent-answer history |
| Honesty rules | `[n]` markers are shown as written: the API does not map them to the sources list, so the UI does not either. A backend failure shows a real error; there is never a synthetic answer |
| Mock mode | Development only (`VITE_MOCK=1`); labelled "Mock environment · backend not connected"; removed from production builds and blocked by `check-bundle.mjs` |

*Screenshots are not included here to stay within the page limit; the demo video shows the dashboard.*

**Evaluation (measured).** Pipeline runs by Nitish on Cineca; scoring is an automatic proxy (must-have numbers and
codes, gold page). Dashboard checks by Kushal.

| Set | Version | Answer type | Key facts | Gold page cited | Latency |
|---|---|---|---|---|---|
| 20 development questions (tuning) | ans-v2, 4 Dec | 19/20 | 0.52 | 6/17 | p50 5.4 s / p95 25 s |
| 20 development questions (tuning) | `freeze-v5` | 17/20 | 0.62 | 7/17 (8 incl. equivalent page) | p50 4.0 s / p95 16.8 s |
| Official test (5) | `freeze-v5` | **5/5** | 4 partial, 1 wrong | – | p50 5.5 s, max 15.9 s |
| Generated test (143) | `freeze-v5` (70B) | 119/143 | 0.58 | 74/98 | p50 3.0 s / p95 6.2 s |
| Generated test (143) | 70B thinking + format | **135/143** | 0.57 | 74/98 | p50 8.7 s / p95 16.2 s* |

\*8 questions in parallel on the shared gateway.

- Reasoning cut wrong-language answers from 18 to 3, and correct clarifications when no length was given went from
  0/6 to 5/6.
- **Strong:** reverse lookup 13/13, material 13/13, length ranges 6/6.
- **Weak:** material numbers 21/31 (every miss quotes the catalogue article number instead of the product-sheet
  number).
- **Independence caveat:** the 143-question generated test set contains **15 translations of the 5 official test
  questions**. The official 5 were never used for tuning.

| Dashboard check | Type | Result |
|---|---|---|
| Unit tests (parser, client, mock, xlsx/jsonl/txt input, exports) | Automated (Vitest) | 37 passed, 4 skipped (need a live backend) |
| End-to-end in headless Edge (all answer types, errors, stop, batch upload, exports, 390 px phone width) | **Mock backend** | 36/36 |
| Production build with no backend running | Real build | 5/5: "Backend unreachable" and the real HTTP 502 error shown; no mock answers |
| Bundle security scan (mock markers, localhost, CDN, credentials) | Every build | Clean |
| Dashboard against the live Leonardo backend | Live | **Not yet performed by us** |

<div style="page-break-before: always"></div>

## 6. Results, limitations, team and reproducibility

**Results.**

- **Answer type:** 5/5 on the official test and 135/143 on the generated multilingual set, so the system decides
  reliably whether to answer, report "not documented", refuse or ask back.
- **Retrieval:** 0.93 top-5 across four languages without a translation layer.
- **Facts:** only partly complete. 0.57–0.62 of key facts appear in the answer, and the gold page is cited 74/98
  times.
- **Response time:** p50 3–9 s depending on the answer model.

**Limitations.**

1. **Material numbers.** The 2025 catalogue and the product sheets give different numbers for the same variant. We
   need SFS to say which is current.
2. **Index gaps.** DoP contents pages are missing, which made one official test question wrong. 70 image-only files
   and 103 pages still have no usable text.
3. **Clarification and two-hop questions.** Clarifying when the membrane is not given scores 0/4; product-combination
   questions are unstable.
4. **Confidence** checks the numbers but not that the cited row is the right one.
5. **Evaluation scope.**
   - Proxy scoring on only 25 official questions.
   - The generated test set overlaps the official one.
   - The retrieval test split was not fully held out.
   - The reasoning fallback has not been re-evaluated.
6. **Dashboard:** not yet tested live end-to-end by us; no streaming, PDF preview or conversation memory.
7. **Latency:** p95 is 16 s with reasoning on the shared gateway.

**Next steps.**

- Fill exact facts deterministically from the structured variant rows.
- Size chunks with the embedder's tokenizer.
- Adopt the exact-lookup ordering fix.
- Index images with verified captions.
- Self-host Apertus for air-gapped deployment.

**Team contributions** (evidence: commit authorship and project documents):

| Member | Contribution |
|---|---|
| **Nitish** (`feature/pipeline`) | Retrieval and answer system `src/sfs_rag`: records, Docling tables, 8B embeddings, hybrid retrieval, rewrite, reranker, Apertus answer step with the reasoning format and fallback, retrieval server, batch runner, evaluations, gold labels; Cineca jobs; FastAPI app and UI contract; dataset category review |
| **Sid** (`feat/sfs-corpus-pipeline`) | Independent corpus extractor (OCR, tables, product codes, validation); `sfs-corpus` (index base) with 374 variants, materials, pull-through tests and image–product links; generated multilingual practice sets (441 train / 143 test) |
| **Kushal** (`feature/data-retrieval`, `feature/dashboard*`) | Dataset investigation; output contract v1.1 and category profiles; shared PDF engine with cell verification; full-corpus, OCR and office extraction; corpus v2 fixes; manual validation; local retrieval experiments E1–E6 with pipeline findings; data-protection tooling; the complete dashboard |

**Collaboration.** Separate branches per member; corpora exchanged through pinned commits; no force pushes or merges into another member's branch; a pre-commit hook blocks data files and secrets.

**Reproducibility.** Branch `feature/pipeline`; evaluated version tagged `freeze-v5`; one A100 GPU; Python
3.12.

```bash
git clone https://github.com/NeonBerg/neonberg-basel-sfs.git && cd neonberg-basel-sfs && git checkout feature/pipeline
bash scripts/setup_env.sh && bash scripts/fetch_corpus.sh      # venv, models, corpora (pinned commits)
cp .env.example .env                                             # LLM_NAME, LLM_BASE_URL, LLM_API_KEY
sbatch -A <ACCOUNT> jobs/embed_cineca.sbatch && sbatch -A <ACCOUNT> jobs/serve_cineca.sbatch
PYTHONPATH=src .venv/bin/python -m sfs_rag.app                   # dashboard + /api on :8800 (SSH tunnel)
PYTHONPATH=src .venv/bin/python -m sfs_rag.batch questions.xlsx  # batch answers, sources, response times
PYTHONPATH=src .venv/bin/python -m sfs_rag.eval_answers --set dev|test|aug-test
cd ui && npm ci && npm test && npm run build                     # dashboard (dev mock: npm run dev:mock)
```

Determinism: exact retrieval, LLM calls at temperature 0 with seed 42, cached by request hash.

**Conclusion.** NeonBerg is a sovereign, citation-first assistant built on Apertus v1.5. It answers in four
languages, cites physical pages, checks its own numbers and says when it does not know. It runs end to end from the
document set to a usable dashboard with batch export. Factual completeness is the main open issue, and it depends
mostly on data questions only SFS can settle.

## License

Creative Commons Attribution 4.0 (CC-BY-4.0). All HackApertus projects are open-sourced.

## References

`docs/TECHNICAL_REPORT.md` (full report) · `docs/PIPELINE.md` · `docs/PROJECT_SUMMARY.md` · `docs/UI_HANDOFF.md` · `experiments/` on `feature/data-retrieval` · Apertus v1.5 · Qwen3-Embedding/Reranker · Docling · Tesseract.
