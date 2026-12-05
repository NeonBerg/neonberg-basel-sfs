# NeonBerg — SFS Product Knowledge Assistant: Technical Report

**Hack Apertus Basel 2026 · Challenge partner: SFS · Team NeonBerg (Nitish, Sid, Kushal)**
Repository: https://github.com/NeonBerg/neonberg-basel-sfs · Status of this report: 5 Dec 2026, ~14:20 CET

> **How to read this report.** Every number below comes from a committed document, a committed result file or a
> command run while writing this report. Each claim names its source (file path or commit). We separate
> **measured** results from **estimates**, and **mock** (synthetic) tests from **live-backend** tests. Where we have no
> evidence, we say so. No dataset text, document names or identifiers beyond those already public in the repository
> are reproduced here.

---

## 1. Executive summary

NeonBerg is a sovereign, multilingual question-answering assistant for SFS flat-roof fastening documentation.
It answers questions in German, English, French and Italian from SFS's 819-file document set. For every fact it cites
the document and physical page, and it says explicitly when something is not documented, out of scope or needs
clarification.

The final system has three parts:

1. **Document extraction (two independent corpora).**
   - Sid's `sfs-corpus` is the index base: 819 documents, 19,192 chunks and 374 structured product variants.
   - Kushal's `verified-corpus` adds cell-level verification and OCR recovery: 23,876 chunks in v1, 32,937 in v2,
     and 840 OCR chunks.
2. **Retrieval and answers** (Nitish's `src/sfs_rag`).
   - Hybrid retrieval over 10,012 records: Qwen3-Embedding-8B dense search, a code-aware BM25 and exact lookup,
     combined with RRF and reranked by Qwen3-Reranker-0.6B.
   - Answers come from **Apertus v1.5 70B** (reasoning variant by default) through the Swiss CSCS/Keera gateway.
   - Citations are mapped in code, every number is checked against the cited pages, and confidence is computed by rule.
3. **Dashboard** (Kushal's `ui/`). A React/Vite web app served by FastAPI. It supports single questions, batch
   upload (.xlsx/.jsonl/.txt) and Excel/JSONL export, and shows the answer first with sources below it.

**Headline measured results** (from `docs/PROJECT_SUMMARY.md`, Nitish's runs on Cineca Leonardo):

| Evaluation | Result |
|---|---|
| Official test set (5 questions, never tuned on), answer type | **5/5**. Facts: 1 wrong, 4 partially correct |
| Augmented held-out set (143 generated questions), answer type | 119/143 (frozen 70B) → **135/143** (70B reasoning + output format) |
| Cross-language retrieval, top-5 hit (382 generated questions) | **0.93** overall (DE 0.95, EN 0.93, FR 0.91, IT 0.91) |
| Response time, augmented set | p50 3.0 s / p95 6.2 s (frozen); p50 8.7 s / p95 16.2 s (reasoning, 8 in parallel) |
| Dashboard unit tests | 37 passed, 4 skipped (live-only), re-run 5 Dec 14:16 |

Main known weaknesses: material numbers (catalogue vs product-sheet numbering), some index gaps, and two-hop questions
(§23).

---

## 2. SFS challenge and problem statement

Source: `challenge_description.md`, `README.md`.

- **Task.** Build an Apertus-based assistant that answers product and standards questions from SFS technical
  documents, with verifiable source references (document + page).
- **Data.** 819 files (PDF, Word, Excel, PowerPoint, video transcripts and images), 1.05 GB zipped and about 3 GB
  unpacked. Personal and commercial data are blacked out, and use is restricted by the dataset disclaimer.
- **Questions.** They arrive in DE, EN, FR and IT and fall into four answer types:
  - **answer**: exact facts such as material numbers, lengths and materials;
  - **not documented**: prices, EAN, stock;
  - **out of scope**: e.g. wind-load design for a building;
  - **clarify**: the product is not named precisely.
- **Scoring** (hidden SFS validation set): answer correctness, source-reference accuracy, handling of uncertainty and
  response time.
- **Jury criteria:** answer quality and traceability, robust document handling, usability, reproducible sovereign
  deployment, and feasibility of SFS integration.
- **Practice data** (`practice_set/`):
  - 10 training questions and 10 extra expert-reviewed training questions;
  - 5 test questions with golden answers, must-have and must-not-say facts, and gold pages.
- **SFS guidance during the deep dive:** *"Simple, cited and honest beats fancy."*

**What makes it hard** (verified during dataset investigation, §5):

- Key facts sit in tables (product ranges, combination tables) that plain text extraction flattens.
- Questions are in four languages, while most product sheets are English only.
- Product-code spellings vary (comma vs period decimals, `×` vs `x`).
- Article numbers repeat on many catalogue pages.
- Older documents contradict current ones.
- About 10% of PDF pages carry content only as vector paths or images, with no text layer.

## 3. Objectives and proposed solution

| Objective | Approach |
|---|---|
| Correct, exact facts | Table-aware extraction (verified cells, Docling rebuild), structured variant rows, exact lookup for codes and material numbers |
| Traceable sources | SFS-format citation per record (document title, language, version, physical page). The model cites `[n]`, and code maps `[n]` to the citation |
| Honest uncertainty | Rule routes (price → not documented, building wind load → out of scope), TYPE tag, computed confidence, check of numbers against the cited pages |
| Multilingual | Multilingual 8B embedder, Apertus 8B query rewrite to EN + DE, reranker, answer in the user's language |
| Sovereign deployment | Apertus via the Swiss gateway; open-weight retrieval models on an EuroHPC GPU; no vector DB, no cloud service |
| Usable by SFS staff | Web dashboard for single and batch questions, with Excel/JSONL export in the batch-runner format |

## 4. End-to-end system architecture

```
 ┌──────────────────────── OFFLINE: knowledge-base build ────────────────────────┐
 │ SFS dataset (819 files, local only, never committed)                          │
 │   ├─ Sid: sfs-corpus extractor ──────────▶ chunks, variants, materials,       │
 │   │   (feat/sfs-corpus-pipeline)           pull-through tests (19,192 chunks) │
 │   └─ Kushal: verified-corpus engine ─────▶ verified chunks/tables + OCR       │
 │       (feature/data-retrieval)             (840 unverified OCR chunks)        │
 │                          │                                                    │
 │   Nitish: build_records ─┴─▶ 10,012 records (+ Docling tables, material lists,│
 │       dedup, superseded flags, SFS citations) ─▶ Qwen3-Embedding-8B (A100)    │
 └───────────────────────────────────────────────────────────────────────────────┘
 ┌──────────────────────────── ONLINE: answering ────────────────────────────────┐
 │ Browser ─▶ React dashboard (ui/dist, served by FastAPI sfs_rag.app, :8800)     │
 │   POST /api/ask ─▶ login node (internet):                                      │
 │      1 language detection (lingua)  2 rule routes  3 Apertus 8B query rewrite  │
 │      4 POST /search ────────────▶ GPU node (no internet): sfs_rag.server       │
 │                                    dense + BM25 + exact → RRF → reranker       │
 │      5 page/table context ◀────── top 60 candidates                            │
 │      6 Apertus 70B (thinking) via CSCS/Keera gateway, temp 0, seed 42          │
 │      7 [n] → citation, number check, confidence rule, TYPE                     │
 │   ◀─ JSON {type, confidence, body, answer, sources[], unsupported_numbers,     │
 │            retrieved[], timings_s, model}                                      │
 └───────────────────────────────────────────────────────────────────────────────┘
```

Retrieval and generation run on different nodes because of the cluster. Cineca GPU nodes have no internet access, and
login nodes kill processes after 600 s of CPU time (`docs/PIPELINE.md` §8.1). On a single machine with a GPU and
internet access, `Assistant()` calls the retriever in-process.

## 5. Dataset investigation, statistics and categories

Kushal ran a read-only, aggregate-only investigation: `src/data_processing/investigation/` (pass 1 inventory, pass 2
PDF, pass 3 other formats), branch `feature/data-retrieval`, commit `27841cd`. Measured:

| Quantity | Value |
|---|---|
| Files / directories | 819 files, 160 dirs (15 top-level categories, max depth 5), 0 empty files |
| Bytes (extracted) | 1,338,473,742 |
| By extension | .pdf 621 (716 MB), .jpg 144 (532 MB), .txt 15, .srt 13, .docx 10, .xlsx 10, .pptx 6 |
| Unique PDFs / pages | 620 / 8,258 |
| Page classes | 7,904 with text, 215 scanned (no text), 81 image + text layer, 14 garbled encoding |
| Text volume | 13.6 M characters |
| Images | 144 JPG, 77 unique |
| Office | 10 xlsx (15 sheets), 10 docx, 6 pptx (42 slides); transcripts: 9 txt + 9 srt placeholders, ~5 real pairs |

- **Page gap.** A 45-page discrepancy between two page counts was traced to one PDF that appears twice in the same
  category.
- **Categories.** The team plan anonymised the 15 categories as D01–D15 and inferred their types. Nitish's review
  (`docs/data_workflow_review.md`) checked them against the real folders and found **6 of 15 wrong**. The most
  important: D12 is Product Sheets (57 PDFs, 213 pages), the most valuable source, not DoPs. Allocation and priorities
  were corrected the same day.

Category sizes (from `docs/PIPELINE.md` §2):

| Category | Files | PDF pages |
|---|---|---|
| Product sheets | 57 | 213 |
| Catalogues (DE/FR/IT, different editions) | 3 | 590 |
| Declarations of Performance (19 languages each) | 101 | 2,121 |
| Technical bulletins 2015–2024 | 321 (192 PDF) | 3,712 |
| Warranties (near-identical) | 227 | 454 |
| Operating instructions (multilingual) | 4 | 1,052 |
| ETA / FM certificates / EPDs / hardboard recommendations | 2 / 25 / 3 / 4 | 39 / 25 / 42 / 7 |
| Product images, pull-through spreadsheet, design refs, contacts | 67 / 1 / 2 / 1 | – |

**Page convention.** The golden answers cite the physical 1-based PDF page, which matches the printed page on the
pages checked. All citations use the physical page; printed-page offsets were not verified corpus-wide.

## 6. PDF extraction and document-processing pipeline

Two extraction pipelines were built in parallel, deliberately, so they could be compared.

### 6.1 Kushal: shared PDF engine and `verified-corpus` (`feature/data-retrieval`)

- **Code.** `src/data_processing/`:
  - `pdf_engine/engine.py`: pypdfium2 for text and reading order, pdfplumber for tables;
  - `verify/checks.py`, `ocr/recover.py`, `office/extract.py`, `images/standalone.py`;
  - `export.py` and `cli.py`.
- **Licensing.** Only permissively licensed libraries: pypdfium2, pdfplumber, openpyxl, python-docx, python-pptx,
  pillow, langdetect. PyMuPDF was avoided (AGPL).
- **Commits:**

| Commit | Milestone |
|---|---|
| `2c27f51` | Shared engine, verification and synthetic tests |
| `0388cd3` | Pilot export: 67 docs, 851 pages, 1,699 chunks, 464 tables |
| `8702e76` | Full corpus: 620 PDFs + 32 office/transcript files, 8,331 pages, 23,036 chunks, 5,521 tables |
| `3e5ad5a` | OCR recovery (836 pages, 840 unverified OCR chunks), image metadata, development coverage |
| `dc9ae4f` | Corpus v2 (engine 0.2.0): strict cell verification, reading-order correction, chunks ≤ 768 tokens, header-gated table status, Sid's variants imported |
| `8af5279` | Manually validated facts (4 fact chunks + 1 overlay); 32,937 chunks, 21,765 verified |
| `77c1ae6` | Published experiments |

- **Pilot.** On the critical pilot (67 docs, 851 pages):
  - verification reported 0 errors;
  - all 8 gold pages were extracted correctly;
  - 12 of 15 must-have numbers were found on their gold pages.

### 6.2 Sid: `sfs-corpus` (`feat/sfs-corpus-pipeline`)

- **Code.** `src/corpus_extract.py`, `corpus_tables.py`, `corpus_ocr.py`, `corpus_codes.py`, `corpus_validate.py`,
  plus a SQL schema. Commits `18fd4ac` and `faa0048`.
- **Coverage** (`docs/corpus-validation-summary.json`):
  - 819 documents and 19,192 chunks: 15,856 PDF text, 236 OCR, 1,026 transcript;
  - 106 products, 144 images (103 linked to products);
  - 76 duplicates collapsed.
- **Structured data.** **374 product variants** (52 families) with merged-cell inheritance, 51 materials and
  119 pull-through tests.

### 6.3 Nitish: index records and table rebuild (`feature/pipeline`)

- **`build_records.py` (`7400a06`, `fce46ca`):**
  - base: Sid's chunks;
  - removes chunks under 40 characters (906) and chunks not in DE/EN/FR/IT (6,756), and collapses 2,262 exact
    duplicates;
  - adds 715 of Kushal's 840 OCR chunks, filtered for junk and other languages, marked `trust: ocr`;
  - **result: 10,012 records** (EN 5,626, DE 2,147, IT 981, FR 572, unknown 686).
- **`tables.py`.** Docling (TableFormer, with cell text taken from the PDF text layer, so no OCR or generation)
  rebuilt 947 tables. Very large grids fall back to pdfplumber. Tables become row records, whole-table records and
  per-material product lists.

## 7. OCR, vector-drawn text, tables, images and metadata

| Challenge | Finding (measured) | Resolution |
|---|---|---|
| Text drawn as vector paths | Pilot: 33 pages had text only in the header; the content was drawn as vector paths. Corpus estimate from pass 2: 740 sparse-text pages (most in technical bulletins) + 128 no-text or garbled pages | Local OCR (Tesseract 5.4.0, Apache-2.0, offline) |
| OCR recovery (`3e5ad5a`) | 836 pages OCR'd, giving 840 chunks, all `unverified`. Pages with no usable text fell from 229 to 103. Median junk share 14%; 58 chunks over 40% junk (rotated tables); 68% unknown language | Additive only; ranked ×0.8 at retrieval; never the sole support for a number |
| Garbled font encoding | ~26 pages with letters shifted by 3 | Flagged; partly recovered by OCR |
| Table cell order | pdfplumber sorted characters in some cells by position: 6,522 cells in 1,601 tables across 91 documents | v2 uses pdfium reading order; 108 of 110 audited cells corrected, 8 left unverified |
| Lines dropped in table areas | 371 of 374 article numbers present | Whole-word table-line consumption: 374 of 374 |
| Tables verified without a header | 493 | Header-gated verification: 0 |
| Leaked control character (U+0002) | 3,231 chunks | Removed |
| Region OCR on 16 hard candidate pages | Recovered 0 of 16 facts not on the expected page, and 2 of 3 facts that were only in unverified chunks | Not adopted |
| VLM (Qwen2.5-VL-7B Q4, local) | Failed a rotated combination-table test | **Discontinued** (`experiments/vlm_experiment.md`) |
| Apertus vision for image captions | Invented table numbers in a test (`docs/PIPELINE.md` §9.4) | Deferred; 70 image-only files not indexed |
| Images | Standalone images: metadata and filename-based product associations (Sid: 103 of 144 linked) | Not used for answering |

Sources: `experiments/technical_findings.md`, `experiments/ocr_experiments.md` and `experiments/vlm_experiment.md` on
`feature/data-retrieval`, and `docs/PIPELINE.md` §6.4.

## 8. Knowledge-base schema, chunking and verification

- **Output contract.** `src/data_processing/kb_output_schema.md` (v1.1) and `kb_category_profiles.md` (per-category
  extraction profiles). Agreed on 4 Dec, then reconciled with Nitish's **11 mandatory chunk keys**:
  - id, document, page, text, language, category, products, content type, verification status, provenance and
    locator;
  - the published files contain the exact key names.
- **Two separate axes.**
  - `verification_status`: verified, unverified or failed.
  - `provenance`: extracted, derived, inferred or generated.
- **Chunking.**
  - Agreed target: 512–768 tokens, 80 overlap, page-bounded.
  - v2 enforces ≤ 768 tokens and splits oversized rows into row records that repeat identifiers and headers.
  - Nitish's index uses Sid's chunks (≤ 1,500 characters) plus table row records.
- **Verification.**
  - A table is `verified` only when every cell agrees exactly with an independent pdfium read **and** a header was
    detected.
  - Text coverage is measured per page; only 4 pages are below 0.995 (minimum 0.957).
- **Imported variants.** Sid's variants were re-checked against the source pages: article number 374/374, length
  326/326, pack quantity only 120. The other 254 pack quantities are marked unconfirmed.
- **Manual corrections.** A corrected table never promotes the original. An overlay marks the original
  `superseded_by_manual_correction`. The 4 validated facts were selected through the development questions and are
  reported separately in every comparison.
- **Pinned contract test.** Nitish's `build_records` reproduces 10,012 records exactly from the pinned corpora.

## 9. Extraction experiments and quantitative results

Kushal ran these local experiments with Nitish's retrieval code: a 0.6B embedder on the 17 development questions that
have gold pages. Results: `experiments/results/retrieval_summary.json` and `embedding_runs.json` on
`feature/data-retrieval`.

| Run | Corpus | hit@1/3/5/10 | MRR | facts@5 |
|---|---|---|---|---|
| E1 | Sid's records (baseline) | 6/6/7/8 | 0.375 | 10/16 |
| E2 | Kushal's verified chunks only | 4/5/6/7 | 0.286 | 8/16 |
| E3 | E2 + OCR | = E2 | 0.286 | 8/16 |
| E2 without the 4 dev-derived facts | | 3/4/5/6 | 0.224 | 7/16 |
| E4 | E2 + exact-lookup ordering fix | FS-003 rank 9 → 2 | 0.309 | 9/16 |
| E5 / E6 / E5+E6 | baseline + validated facts / + 539 novel verified records | identical to E1 | 0.375 | 10/16 |

**Why the verified corpus lost on retrieval:**

1. Nitish's `exact()` cut each product list to 200 records in ID order *before* sorting variants first. In Kushal's
   corpus the first variant row sat at position 462 of 479.
2. Kushal's corpus had no materials records.
3. 12% of Kushal's records exceed the embedder's 1,024-token limit, because the chunk budget used a characters/4
   estimate. Measured with the Qwen3 tokenizer: 422,479 tokens are truncated, against 24,599 for the baseline.

**Decision.** Sid's corpus stays the index base, with Kushal's OCR added on top (`docs/PIPELINE.md` §6.7). The
exact-ordering fix was recommended to Nitish but is not confirmed as merged.

**Corpus comparison** (`experiments/corpus_comparison.md`). Kushal's v1 had empty `products` on 99.5% of chunks, page
headers as titles and flattened merged cells. Sid's corpus had product tags on 45% of chunks, clean titles and correct
merged-cell inheritance. These properties drove the choice of base (`docs/PIPELINE.md` §6.4–6.5).

## 10. Embeddings, indexing, retrieval and ranking

- **Embedder.** Qwen3-Embedding-**8B** (4096-d, bf16, `max_seq_length` 1024). Embedding the 10,012 records took
  6.5 min on one A100 (Cineca).
  - 0.6B was tested locally by Kushal (§9). The 8B was chosen for cross-lingual strength (DE/FR/IT questions against
    EN sheets).
- **Index.** A 164 MB NumPy matrix searched by brute-force cosine in about 30 ms. No vector database. Retrieval is
  exact and deterministic.
- **BM25.** The tokenizer keeps product codes whole, also emits their parts, and normalises `,`→`.` and `×`→`x`.
- **Exact lookup.** Material numbers (7 digits) and normalised product codes; variant rows and product sheets come
  first.
- **Fusion.** Reciprocal Rank Fusion with weights dense 1.0, BM25 1.0, exact 0.7. OCR records ×0.8, superseded ×0.7.
- **Query rewrite.** Apertus 8B rewrites the question to EN + DE + product terms (+0.6 s).
- **Reranker.** Qwen3-Reranker-0.6B, on by default since 5 Dec.

**Retrieval on 17 development questions** (Cineca job, `docs/PIPELINE.md` §8.3, before the 5 Dec table rebuild):

| Setup | hit@1 | hit@3 | hit@5 | hit@10 | MRR | Retrieval time |
|---|---|---|---|---|---|---|
| hybrid | 5 | 6 | 6 | 8 | 0.333 | 30 ms |
| + 8B rewrite | 4 | 7 | 8 | 9 | 0.315 | 89 ms (+0.6 s) |
| + 70B rewrite | 4 | 8 | 8 | 9 | 0.350 | 117 ms (+~15 s) |
| + reranker 0.6B | 3 | 7 | 8 | 10 | 0.304 | ~1 s |

**Cross-language retrieval** (382 generated questions, gold = evidence chunk, top-5 with rewrite + reranker; rounds
v1 → 3):

| Round | v1 | 1 (tables) | 2 (dedup, drafts) | 3 (diversity, row lines) |
|---|---|---|---|---|
| all | 0.92 | 0.89 | 0.91 | **0.93** (top-10 0.98) |

- In round 3 per language: DE 0.95, EN 0.93, FR 0.91, IT 0.91.
- On the 92 answerable test-split questions: 0.96.
- **Caveat** (stated in `PROJECT_SUMMARY.md`): retrieval rounds were measured on train and test together, so the test
  split is not fully held out for retrieval.

## 11. Apertus usage and answer generation

- **Models**, via the OpenAI-compatible CSCS/Keera gateway:
  - `apertus-v1-5-8b` for query rewriting;
  - `apertus-v1-5-70b-thinking` for answers, the default since 5 Dec ~10:00 (`fba1b41`);
  - `apertus-v1-5-70b` restores the frozen `freeze-v5` behaviour.
- **Configuration.** `LLM_NAME`, `LLM_BASE_URL` and `LLM_API_KEY` (or the `APERTUS_*` equivalents) in `.env`.
- **Generation settings.**
  - Every call runs at temperature 0 with seed 42.
  - Calls are cached under a hash of the full request (`artifacts/llm_cache.jsonl`), so repeated questions give
    repeated answers.
- **Context.** Grouped by page. The model sees the whole page (≤ 4,000 characters), or the whole table (≤ 6,000
  characters) when a table row is hit.
- **Prompt rules:**
  - use the numbered sources only and cite `[n]`;
  - give the material number and packing unit for every named variant;
  - say "not documented" and point to the web shop or sales;
  - refuse out-of-scope questions;
  - ask back when the product is ambiguous;
  - answer in the user's language;
  - end with a TYPE tag.
- **Reasoning model** (`PROJECT_SUMMARY.md` §9.4).
  - It reasons only when told to. With the long prompt it wrote its reasoning as plain English text, which gave
    82 of 143 answers in the wrong language.
  - Fix: a fixed `REASONING:` (≤ 10 lines) / `ANSWER:` / TYPE format. Code keeps only the answer; the reasoning is
    stored for audit.
  - Runaway reasoning hit the 4,000-token limit in 4 of 147 replies (2.7%).
  - Fallback: if a reply is over 8,000 characters, has no answer, or has reasoning leaked into the answer, it is
    answered again by the non-thinking 70B. The fallback was added after the run; the numbers were not re-run.
- **Measured gateway latency** (one short answer): 8B 0.7 s, 70B 3.7 s.
- **No fine-tuning.** 20 Q&A pairs are too few, a fine-tuned model cannot be served through the gateway, and the
  errors were in retrieval and parsing.

## 12. Grounding, citations, trust and hallucination mitigation

- **Citations are built in code, not by the model.** The model writes `[n]`, and code maps it to an SFS-format
  citation (document title | language | version, page).
  - The dashboard shows markers exactly as written. Per the API contract, markers are *not* indexes into the
    `sources` array, so the UI never invents a link between a marker and a source.
- **Number check.** Every number in the answer is searched on the cited pages. Missing ones are returned as
  `unsupported_numbers`, and the dashboard shows them as a warning.
- **Computed confidence.**
  - *High*: cited, every number found, and no OCR or superseded source.
  - *Low*: no citation, or an unsupported number.
  - The model is never asked for its own confidence.
- **Rule routes.** Prices go to "not documented" and building wind-load design to "out of scope", in four languages.
- **Older documents.** They are labelled "OLDER DOCUMENT" in the context and ranked ×0.7.
  - Caveat from Kushal's review: the superseded rule groups versions only within one folder. On the corpora as built
    it marked 0 records automatically, so the two drafts were marked by hand.
- **Unverified content.** OCR text is penalised (×0.8) and makes confidence non-high.
- **Remaining gap.** A wrong answer can still be marked "high": one development question got the wrong table row
  with high confidence (`docs/PIPELINE.md` §8.4). The confidence rule checks numbers, not whether the cited row is the
  right one.

## 13. Dashboard architecture and design decisions

Kushal built the dashboard in `ui/`. Branches: `feature/dashboard` (`372562a`) and `feature/dashboard-polish`
(`043dabc`, `6880919`). `feature/pipeline` `c54ab11` sits on top of them.

- **Stack:**
  - React 19, Vite 8, TypeScript 7, Tailwind 4, shadcn/radix;
  - lucide-react, motion, react-markdown + remark-gfm;
  - fflate (MIT) for xlsx;
  - Inter self-hosted via @fontsource.
  - No runtime CDN, no hardcoded external API URL, no credentials in the frontend.
- **Build and serving.**
  - `base: "./"` and relative `/api` paths. `ui/dist` is committed, because Leonardo has no Node.js.
  - FastAPI (`src/sfs_rag/app.py`, `c54ab11`) serves it at `/` on port 8800, reached through an SSH tunnel.
  - In development, Vite proxies `/api` to `localhost:8800`.
- **API layer** (`src/api/`):
  - typed contract, runtime parser (`parse.ts`), and an `ApiError` with kinds http, network, timeout, aborted and
    contract;
  - timeouts: health 10 s, ask 300 s.
- **Mock mode** for development only.
  - `VITE_MOCK=1` (`npm run dev:mock`) loads a dynamically imported mock client with synthetic fixtures. It covers
    every answer type, errors, slow responses and degraded health.
  - The mock is labelled "Mock environment · backend not connected".
  - Production builds tree-shake the mock, and `scripts/check-bundle.mjs` fails the build if mock markers,
    `localhost:8800`, CDN URLs, private path fragments or credential markers appear in `dist`.
  - A live-backend failure is shown as a real error and never falls back to synthetic answers.
- **Design.**
  - NeonBerg identity: SFS-red accent `#E30613` on a calm canvas; Inter.
  - Signature loader: an SVG cube orbit that shows elapsed time and a "Stop request" button. It has no fake progress
    bar and no fake stages or chain-of-thought; its rotating copy is decorative and runs on the browser clock.
  - Motion respects `prefers-reduced-motion`, plus a manual toggle.
  - Responsive down to a 390 px phone width.
- **Answer-first layout** (`6880919`). Sources moved below the answer. Users read the answer and its type and
  confidence first, then check evidence. The source cards keep citation, file and page, with a copy button per source.
- **Polish** (`043dabc`):
  - recent-answer history in the sidebar;
  - a `ResponseActivity` panel with backend timings, model and searched pages;
  - per-type notices and the confidence badge;
  - a "+N more sources" disclosure after 3 sources.

## 14. Single questions, batch upload, answers and sources

- **Single question.**
  - Composer: Enter sends, Shift+Enter adds a new line, Esc cancels, and IME composition is guarded.
  - Stop replaces Send while a request is pending.
  - After an error or a stop, the question is restored to the composer.
  - After a *clarify* answer, focus returns to the input.
- **Batch.**
  - Three inputs: paste several questions; upload `.xlsx` (column Question/Questions/Frage/Fragen + optional ID,
    matching `sfs_rag.batch`), `.jsonl` or `.txt`.
  - Limits and checks: 10 MB; line-numbered parse errors; duplicate-ID warnings; auto IDs `Q001…` as in
    `batch.py`.
  - Processing is **sequential over `POST /api/ask`**, because the backend has no batch endpoint, and it never
    overlaps with a single question. This protects the shared retrieval server.
  - The run shows progress and lets you "Stop after current question" (the rest are marked skipped). Results appear
    in an expandable table.
- **Exports.**
  - Excel: sheet "Answers" with columns ID, Question, Answer, Sources, Confidence, Type, Response time (s), Started,
    identical to `batch.py`.
  - JSONL: the full response plus id, started and response_time_s. Errors use the `batch.py` shape.
  - The xlsx reader and writer are written from scratch (regex XML + fflate), with no SheetJS dependency.
- **Answer display.**
  - Shows the type badge and notice, the confidence badge, the language, Markdown with GFM tables (scrollable), the
    unsupported-number warning, sources, a collapsible list of searched pages, and technical details.
  - "Copy answer" copies the full `answer`, including its sources footer.

## 15. Frontend–backend integration and API

The contract is in `docs/UI_HANDOFF.md` (`c54ab11`):

- `POST /api/ask {question}` returns:
  - `question`, `language`, `type`, `confidence`;
  - `body` (the answer text), `answer` (with footer);
  - `sources[{citation,file,page}]`, `unsupported_numbers`, `retrieved`;
  - `timings_s`, `model`, `prompt_version`.
- `GET /api/health {ok, retrieval}`.
- `GET /api/examples`. The UI no longer uses it.
- Errors: non-200 responses with `detail`.

**Integration status.**

- **Integrated in code: yes.** `c54ab11` adds `sfs_rag.app` (FastAPI) on top of the dashboard commits. It serves
  `ui/dist`, falls back to a basic page if `dist` is missing, and logs to `artifacts/ui_log.jsonl`.
  - The same commit cut language detection from 0.3–6.5 s to ~1 ms on the shared login node (`RAYON_NUM_THREADS=1`).
  - It also adds `ui/mock/ask.json`, 8 real backend responses.
- **Live end-to-end test of the dashboard against the real backend: not evidenced in this report.**
  - All dashboard verification by Kushal used the mock or a production build with no backend (§16).
  - `npm run smoke -- <url>` (`live.smoke.test.ts`) exists for the live check but was not run against Leonardo by us.

## 16. Testing, evaluation metrics and measured results

### Pipeline (Nitish; Cineca; automatic proxy scoring on must-have numbers and codes plus the gold page)

| Set | Version | Answer type | Key facts | Gold page cited | Latency |
|---|---|---|---|---|---|
| 20 dev (tuning) | ans-v2 (4 Dec) | 19/20 | 0.52 | 6/17 | p50 5.4 s / p95 25 s |
| 20 dev (tuning) | `freeze-v5` | 17/20 | 0.62 | 7/17 (8/17 incl. equivalent) | p50 4.0 s / p95 16.8 s |
| Official test (5) | `freeze-v5` | **5/5** | 1 wrong, 4 partial | – | p50 5.5 s, max 15.9 s |
| Augmented test (143) | `freeze-v5` (70B) | 119/143 | 0.58 | 74/98 | p50 3.0 s / p95 6.2 s |
| Augmented test (143) | 70B thinking + format | **135/143** | 0.57 | 74/98 | p50 8.7 s / p95 16.2 s* |

\* measured with 8 questions in parallel on the shared gateway.

- **Strong:** reverse lookup 13/13, material 13/13, length ranges 6/6; with reasoning, refusals 16/17 and
  clarify-length 5/6.
- **Weak:** material numbers 21/31 (all 10 misses quote the catalogue article number instead of the product-sheet
  number); clarify-membrane 0/4.
- **Official test failure:** the DoP-languages question was wrong because the DoP's contents pages are not indexed.

**Independence caveat** (found in Kushal's review, `experiments/technical_findings.md` §5): Sid's augmented *test*
split contains **15 translations of the 5 official held-out test questions**. The 143-question results therefore
include the official test questions in other languages. The augmented *train* split was never used, and the official
5 were never tuned on. The "translated questions 15/15" row in `PROJECT_SUMMARY.md` is effectively a measure on the
official test set.

### Dashboard (Kushal)

| Check | Type | Result |
|---|---|---|
| Unit tests (Vitest): parser, live client, mock, xlsx/jsonl/txt parsing, exports | automated | **37 passed, 4 skipped** (live smoke, needs `LIVE_API_URL`); re-run 5 Dec 14:16 |
| End-to-end in headless Edge (CDP): single questions, all answer types, errors, stop, batch upload, exports, phone widths | **mock backend** | 36/36 checks passed (4–5 Dec session) |
| Production build with no backend | real build, no server | 5/5: shows "Backend unreachable" and a real HTTP 502, no mock banner, no synthetic answers |
| Exported xlsx | automated | Opens in openpyxl; sheet "Answers"; header frozen |
| Bundle security scan (`check-bundle.mjs`) | every build | No mock code, `VITE_MOCK`, localhost URL, CDN or credential markers in `dist` |
| Dashboard against the live Leonardo backend | live | **Not performed by us; no evidence available** |

### Data processing (Kushal)

- 19 synthetic-PDF tests pass (`src/data_processing/tests/`).
- The verify command reported 0 errors on the exports.

## 17. Significant technical problems, causes and resolutions

| Problem | Root cause | Attempts | Resolution / status |
|---|---|---|---|
| PDF pass 2 hung at ~60 documents | `ProcessPoolExecutor(max_tasks_per_child=…)` deadlock on Windows / Python 3.12 | Reduced the worker count | Checkpointed results (JSONL) + stall watchdog; the run completed. **Resolved** |
| Pages "with text" but no content | Content drawn as vector paths; only the header is text | Native extraction; region OCR; VLM | Tesseract OCR of 836 pages (unverified, penalised). **Partly resolved** (103 pages still failed) |
| Scrambled table cells | pdfplumber position sort inside cells | – | pdfium reading order + strict cell comparison (v2). **Resolved**; 8 cells unverified |
| Oversized chunks / truncated embeddings | characters/4 token estimate | – | ≤ 768 estimated tokens in v2. Tokenizer-based sizing **not applied** |
| Wrong category mapping (6/15) | Categories inferred from anonymised IDs | – | Re-allocation on 4 Dec. **Resolved** |
| Flattened tables in retrieval | Plain-text extraction | Kushal's verified tables; Sid's variants | Docling rebuild of 947 tables + row records. **Resolved** for most; two-hop questions remain |
| Catalogue vs product-sheet numbers | Different numbering editions | Prompt rule | **Open**: question for SFS; 10 of 31 misses |
| Exact-lookup truncation | Cut to 200 in ID order before sorting | Local fix (E4) | Recommended to Nitish; **adoption not verified** |
| Cluster constraints | GPU nodes have no internet; login-node CPU limit of 600 s; Python 3.11 only; Hugging Face Xet download hangs | – | Split retrieval server and LLM client; uv-installed Python 3.12; `HF_HUB_DISABLE_XET=1`. **Resolved** |
| Slow language detection on the login node | Rayon thread contention | – | `RAYON_NUM_THREADS=1`: 0.3–6.5 s → ~1 ms (`c54ab11`). **Resolved** |
| Reasoning leaks and wrong language | Thinking model writes plain-text reasoning | Output format | REASONING/ANSWER format + fallback. **Resolved** (fallback not re-evaluated) |
| Git push 403 | Kushal's GitHub account lacked write access to the org repo | – | Access granted; pushes from `0388cd3` onward. **Resolved** |
| Vitest "failed to find the current suite" on Windows | A lowercase drive letter in the working directory loads two Vitest instances | – | `ui/scripts/vitest.mjs` wrapper normalises the path. **Resolved** |
| Vite 8 dev-server command lock | A second dev server was blocked by the user's running one | – | `--bypass-lock` for test servers; the user's server is never killed |
| `ui/dist` and `.gitignore` | Root `dist/` rule | – | `ui/.gitignore` re-includes `!dist/`; `c54ab11` also keeps `ui/dist` |

## 18. Approaches attempted and abandoned

| Approach | Why abandoned |
|---|---|
| Local VLM (Qwen2.5-VL-7B Q4) for tables and drawings | Failed the rotated combination-table test; discontinued (model files kept locally, no further inference) |
| Apertus vision captions for images | Invented table numbers in a test |
| Region OCR for missing facts | 0 of 16 recovered |
| Kushal's verified corpus as the index base | Lower hit@k (E2 vs E1); missing product tags, materials and token sizing. OCR kept as a supplement |
| Qwen3-Embedding-0.6B | Weaker cross-lingually; 8B chosen |
| 70B query rewrite | Similar hit@k, +~15 s |
| Generator fine-tuning | Too little data; cannot be served through the gateway |
| Translating the corpus | Would corrupt codes and tables; the originals are still needed for citations |
| Example-question cards in the dashboard | Replaced by batch input for the demo handoff |

## 19. Git workflow and collaboration

| Branch | Owner (by commit author) | Head |
|---|---|---|
| `main` | Organisers' template + practice sets | `41691de` |
| `feature/data-retrieval` | Kushal | `77c1ae6` |
| `feat/sfs-corpus-pipeline` | Sid | `d260ac6` |
| `feature/pipeline` | Nitish | `c54ab11` (includes the dashboard commits) |
| `feature/dashboard`, `feature/dashboard-polish` | Kushal | `372562a`, `6880919` |

- **Parallel development on separate branches.** Corpora were exchanged through `scripts/fetch_corpus.sh`, which is
  pinned to commits, so `build_records` is reproducible.
- **Collaboration practice:**
  - no force pushes;
  - no merges into another member's branch;
  - Nitish integrated the dashboard by building on top of `feature/dashboard-polish`.
- **Data protection** (Kushal):
  - a `.gitignore` section for raw formats, embeddings and indexes;
  - a local pre-commit hook that blocks data file types, files > 5 MB, dataset/private path strings and API-key
    values.
- **Publication.** Organisers approved publishing the extracted JSON/JSONL/MD on 4 Dec; the repository is public.
- **Early blocker.** Kushal's first push was refused (HTTP 403) until write access was granted.

## 20. Individual contributions (evidence: commit authorship and documents)

- **Nitish** (`feature/pipeline`, 7 commits) — retrieval and answer system:
  - `src/sfs_rag/`: records, Docling tables, embeddings, hybrid retrieval, rewrite, reranker, Apertus answer step,
    retrieval server, batch runner, evaluations;
  - Cineca/Alex Slurm jobs and setup scripts;
  - gold labels (`eval/`);
  - the reasoning-model experiment;
  - FastAPI app and UI contract;
  - `PIPELINE.md`, `PROJECT_SUMMARY.md` and `data_workflow_review.md`.
- **Sid** (`feat/sfs-corpus-pipeline`, 4 commits) — the index-base corpus:
  - independent corpus extractor with OCR and tables, product codes, validation;
  - `sfs-corpus` with 374 variants, materials and pull-through tests;
  - image–product links;
  - generated and translated practice sets (441 train / 143 test).
- **Kushal** (`feature/data-retrieval`, 7 commits; dashboard branches, 3 commits):
  - dataset investigation;
  - KB output contract v1.1 and category profiles;
  - shared PDF engine with cell verification;
  - full corpus extraction, OCR recovery and office extraction;
  - corpus v2 corrections and manual validation import;
  - local retrieval experiments E1–E6 and pipeline findings;
  - data-protection tooling;
  - the complete dashboard (`ui/`).
- **Not attributed:** work for which there is no commit or document evidence, such as compute-credit or partner
  arrangements, is not attributed here.

## 21. Compute, technologies and dependencies

| Area | Resources / tools |
|---|---|
| GPU | Cineca Leonardo Booster (EuroHPC), 1× A100 for embedding and retrieval; NHR@FAU Alex tried first (queue too long) |
| LLM | Apertus v1.5 8B / 70B / 70B-thinking via the CSCS / Keera gateway (Swiss) |
| Retrieval | Qwen3-Embedding-8B, Qwen3-Reranker-0.6B (open weights), NumPy, BM25, lingua |
| Tables | Docling (own venv, `requirements-docling.txt`), pdfplumber |
| Extraction (Kushal) | pypdfium2, pdfplumber, openpyxl, python-docx, python-pptx, pillow, langdetect, Tesseract 5.4.0 |
| Serving | FastAPI + uvicorn (pinned in `requirements-pipeline.txt`) |
| Frontend | Node.js at build time only; React, Vite, TS, Tailwind, shadcn/radix, motion, react-markdown, fflate |
| Local development | Windows 11 laptop, conda env (Python 3.12), no local Apertus |

**Build time vs runtime.**

- At build time, the system needs internet for models, Python packages and npm.
- At runtime, it needs a GPU node (offline) plus network access to the Swiss Apertus gateway.
- With self-hosted Apertus weights, the whole system could run on-premise or air-gapped. This is untested.

## 22. Deployment and reproducibility

From `README.md` on `feature/pipeline`, `docs/PIPELINE.md` §5 and §8.2, and `ui/README.md`. Commands are summarised;
the account name and API key are placeholders.

```bash
git clone https://github.com/NeonBerg/neonberg-basel-sfs.git && cd neonberg-basel-sfs
git checkout feature/pipeline
bash scripts/setup_env.sh && bash scripts/fetch_corpus.sh       # venv, models, pinned corpora
cp .env.example .env    # set LLM_NAME, LLM_BASE_URL, LLM_API_KEY
sbatch -A <ACCOUNT> jobs/embed_cineca.sbatch                     # records + embeddings (GPU)
sbatch -A <ACCOUNT> jobs/serve_cineca.sbatch                     # retrieval server (GPU node)
PYTHONPATH=src .venv/bin/python -m sfs_rag.app                   # dashboard + /api on :8800 (login node)
ssh -L 8800:localhost:8800 <login-node>                          # open http://localhost:8800
PYTHONPATH=src .venv/bin/python -m sfs_rag.batch questions.xlsx  # CLI batch (same export format as the UI)
```

Dashboard development (no backend needed for the mock):

```bash
cd ui && npm ci && npm run dev:mock      # synthetic, clearly labelled
npm run dev                              # proxies /api to localhost:8800
npm run build && npm test                # build includes the bundle security check
```

**Reproducibility aids.**

- Pinned corpus commits, deterministic record IDs, exact retrieval, and temperature-0 seeded and cached LLM calls.
- Tag `freeze-v5` for the frozen evaluation version.
- Evaluation outputs are in the git-ignored `artifacts/`, so they are **not in the repository**. The tables above are
  quoted from the committed docs.

## 23. Limitations and future work

- **Index gaps.** DoP contents pages are not indexed. 70 image-only files are not indexed. 103 pages still have no
  usable text.
- **Material numbers.** The 2025 catalogue and the product sheets give different numbers for the same variant, and
  SFS has not yet said which is current. Planned fix: fill exact facts deterministically from the variant data.
- **Clarifying questions.** Unstable (clarify-membrane 0/4). Two-hop questions (product combinations) remain
  unreliable.
- **Confidence.** Confidence can be "high" for a wrong table row. Possible fix: require the question's key product
  in the cited row.
- **Truncation.** 12% of Kushal's records exceed the embedder's token window. Tokenizer-based chunking is needed
  before those records could be used.
- **Latency.** p95 is 16 s with reasoning on a shared gateway. No dedicated inference capacity was tested.
- **Evaluation.**
  - Scoring is an automatic proxy on only 20 + 5 official questions.
  - The augmented test set overlaps with the official test set (§16).
  - The retrieval test split was not fully held out.
- **Dashboard.**
  - No live end-to-end test by us.
  - No streaming (the API has none).
  - No PDF preview, and no conversation memory.
  - Citation markers are not linked to sources, by design, because the API does not define that link.
- **Future work:**
  - tokenizer-aware chunking;
  - the exact-lookup fix;
  - structured fact fill;
  - image and diagram indexing with verified captions;
  - a 4B reranker;
  - self-hosted Apertus for air-gapped deployment;
  - pgvector or Databricks Vector Search.

## 24. Business value for SFS

- **Faster answers.** Sales and technical support answer product questions in four languages in seconds, with page
  citations that a human can verify. Typical questions are material numbers, lengths, compatibility and
  pull-through values.
- **Trust by design.** "Not documented" instead of guessing, computed confidence, flagged unsupported numbers and an
  audit trail (cached answers and reasoning). This matches the ethics requirement for human verification before
  engineering use.
- **Sovereign deployment.** Swiss LLM, open-weight retrieval models and no cloud vector database. The vectors and
  metadata port directly to Databricks Vector Search or pgvector.
- **Data quality findings with direct value to SFS.**
  - Inconsistent catalogue and product-sheet numbers.
  - Superseded documents still in circulation.
  - Pages without a text layer.
- **Batch mode.** Mirrors how SFS will run evaluation question sets and exports to Excel.

## 25. Conclusion

NeonBerg delivers an end-to-end, citation-first assistant on Apertus v1.5. The pipeline answers the official test
questions with the correct answer type (5/5) and reaches 135/143 on a generated multilingual set with the reasoning
model. Facts are still only partly complete, mainly because of material-number ambiguity and index gaps.

Two independent extraction pipelines let the team choose its index base on evidence and recover OCR content. The
dashboard turns the pipeline into a usable tool for single and batch questions. Its integration is complete in code;
a live end-to-end validation of the dashboard is still outstanding.

## 26. Appendix and references

**Key files**

- `src/sfs_rag/`: pipeline.
- `docs/PIPELINE.md`, `docs/PROJECT_SUMMARY.md`, `docs/data_workflow_review.md`, `docs/UI_HANDOFF.md` (`c54ab11`).
- `ui/`: dashboard (`ui/README.md`).
- `feature/data-retrieval`:
  - code: `src/data_processing/`, `kb_output_schema.md`, `kb_category_profiles.md`;
  - experiments: `experiments/technical_findings.md`, `experiments/corpus_comparison.md`,
    `experiments/local_embedding.md`, `experiments/ocr_experiments.md`, `experiments/vlm_experiment.md`;
  - results: `experiments/results/*.json`.
- `feat/sfs-corpus-pipeline`: `src/corpus_*.py`, `docs/corpus-validation-summary.json`.
- `eval/dev_gold.json`, `eval/test_gold.json`: gold pages.

**Key commits:** `27841cd`, `2c27f51`, `0388cd3`, `8702e76`, `3e5ad5a`, `dc9ae4f`, `8af5279`, `77c1ae6`
(data); `faa0048`, `d260ac6` (Sid); `7400a06`, `7141929`, `fce46ca`, `183751f`, `fba1b41`, `c54ab11`
(pipeline); `372562a`, `043dabc`, `6880919` (dashboard).

**External:** Apertus v1.5 (huggingface.co/swiss-ai), Qwen3-Embedding / Qwen3-Reranker, Docling, Tesseract,
pypdfium2, pdfplumber, FastAPI, React, Vite.

**Licence:** project code under the repository licence; the SFS documents are not redistributed (dataset disclaimer).
