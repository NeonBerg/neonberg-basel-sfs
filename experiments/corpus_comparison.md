# Corpus comparison E1–E6

**Question:** does our corrected data processing (`verified-corpus/` at `8af5279`) give better retrieval
than Sid's corpus when used inside Nitish's pipeline (`feature/pipeline` at `7141929`)?

**Answer:** no. Our corpus is lower as the primary knowledge base, and neutral as a complement.

## Setup (identical for every run)

- **Embedding:** Qwen/Qwen3-Embedding-0.6B, bf16, `max_seq_length` 1024, Nitish's query instruction.
- **Retrieval:** `sfs_rag.retrieve.Retriever`, unchanged.
  - Hybrid of dense, BM25 and exact lookup, fused with RRF weights 1.0 / 1.0 / 0.7.
  - OCR records ×0.8, superseded records ×0.7.
  - No query rewrite, no reranker, no LLM call.
- **Evaluation:** `sfs_rag.eval_retrieval` scoring functions on the 17 development questions that have gold
  pages (`eval/dev_gold.json`); the gold file is unchanged.
  - Metrics: hit@k is the gold (file, page) within the top k; facts@5 means a top-5 hit contains the
    question's key facts, gold page or not.
  - The held-out test set and Sid's generated augmented test split were not used.
- **Corpora:**
  - E1 uses Nitish's pinned inputs: Sid `faa0048` and our OCR chunks from `3e5ad5a`.
  - E2–E6 use our corpus at `8af5279` through a local adapter (`scripts/pipeline_local/build_records_ours.py`).
- **Embeddings:** reused wherever the record ID and embedding text were unchanged (`sfs_rag.embed`'s cache).

## Results

| Run | Records | hit@1 | hit@3 | hit@5 | hit@10 | MRR | facts@5 |
|---|---|---|---|---|---|---|---|
| E1 baseline: Sid + our OCR | 10,012 | 6 | 6 | 7 | 8 | 0.375 | 10/16 |
| E2 our verified corpus | 11,155 | 4 | 5 | 6 | 7 | 0.286 | 8/16 |
| E2 without the 4 validated facts | 11,151 | 3 | 4 | 5 | 6 | 0.224 | 7/16 |
| E3 = E2 + our OCR | 11,870 | 4 | 5 | 6 | 7 | 0.286 | 8/16 |
| E4 baseline + exact-lookup fix | 10,012 | 6 | 6 | 7 | 8 | 0.375 | 10/16 |
| E4 E2 + exact-lookup fix | 11,155 | 4 | 6 | 7 | 7 | 0.309 | 9/16 |
| E5 baseline + 4 validated facts | 10,016 | 6 | 6 | 7 | 8 | 0.375 | 10/16 |
| E6 baseline + 539 native records | 10,551 | 6 | 6 | 7 | 8 | 0.375 | 10/16 |
| E5 + E6 | 10,555 | 6 | 6 | 7 | 8 | 0.375 | 10/16 |

E5, E6 and E5 + E6 are identical with and without the exact-lookup fix.

**Reference runs:**
- Without dense retrieval (E1 records, BM25 + exact only): hit@1 4, hit@5 6, MRR 0.284, facts@5 9/16.
- Nitish's documented 8B run (A100, hybrid, no rewrite): hit@1 5, hit@5 6, hit@10 8, MRR 0.333, facts@5 12/16.

Retrieval latency (p50) was 65–76 ms for all full-index runs, except one first E1 run at 212 ms. The first
query after loading takes several seconds for model warm-up.

### Per question (fused rank of the gold page; "–" = not in the top 10)

| Question | E1 | E2 | E2 no VF | E4 (E2) | E5 | E6 |
|---|---|---|---|---|---|---|
| FS-003 | 1 | 9 | 9 | 2 | 1 | 1 |
| FS-006 | 1 | 1 | – | 1 | 1 | 1 |
| FS-017 | 1 | 1 | 1 | 1 | 1 | 1 |
| FS-X03 | 1 | 1 | 1 | 1 | 1 | 1 |
| FS-X04 | 4 | 4 | 5 | 4 | 4 | 4 |
| FS-X06 | 1 | 1 | 1 | 1 | 1 | 1 |
| FS-X09 | 8 | – | – | – | 8 | 8 |
| FS-X10 | 1 | 2 | 2 | 2 | 1 | 1 |

FS-004, FS-009, FS-030, FS-032, FS-X01, FS-X02, FS-X05, FS-X07 and FS-X08 are outside the top 10 in every run.
Dense, BM25 and exact sub-ranks are in `results/retrieval_per_question.json`.

## What each experiment did

**E1 baseline.** Nitish's `build_records` on his pinned inputs reproduced his documented record set exactly:
- 10,012 records: 9,177 Sid, 715 our OCR, 120 Sid OCR
- 3,506 records with product tags, 1,037 with material numbers

**E2 our verified corpus.** The adapter keeps:
- verified non-OCR text and table chunks;
- the 4 `validated_fact` chunks;
- product variants rebuilt from `variants.jsonl` with validated fields only. All 374 have the article number
  confirmed on the page; lengths are included only when found in the article's row; the 254 pack quantities
  not confirmed in the row are omitted.

It applies Nitish's filters:
- language detection, keeping DE, EN, FR, IT and unknown;
- a minimum length;
- his exact-duplicate collapse, product tagging and citation format.

Further handling:
- **Suppression:** `validations.jsonl` suppresses the 1 superseded table in favour of its correction.
- **Product tagging:** product families are tagged from our own vocabulary of 551 codes, taken from variants,
  product codes and product-sheet file names.
- **Office files:** use `page = None` with sheet, slide or cue locators, the same convention as Sid's records.
- **Tables:** not indexed separately, because every table is already in its table chunks.

| Excluded | Records |
|---|---|
| Unverified table chunks | 9,988 |
| OCR | 840 |
| Other languages | 8,411 |
| Short | 670 |
| Unverified text | 89 |
| Duplicates | 2,728 |

**E3** adds our 840 OCR chunks with Nitish's own OCR filters: junk ratio, length, language, trust "ocr" with a
×0.8 penalty. 715 are kept. It reused all 11,155 E2 vectors and embedded only the 715 new ones.

**E4** patches `Retriever.exact()` locally (`smoke_eval.py --exact-fix`).
- **Change:** collect the full product lists, apply Nitish's own priority sort (variants, then product sheets
  and catalogues), and only then cut to k.
- **Why:** the original cuts each product list to 200 records in record-ID order first. For our corpus, the
  queried product list in FS-003 has 479 records and the first variant sits at position 462, so variants never
  reached the sort. In the baseline the list has 217 records and the first variant is at position 24.

**E5** adds our 4 manually validated fact chunks to the unchanged baseline.
- **Numbers:** all 15 numbers in them already appear in baseline records of the same pages, so there is no
  numeric conflict and no baseline record was removed. They add the link between value and row, not new values.
- **Ranks:** one ranks 1 for FS-006, a page the baseline already ranks first. The others rank 93, 138 or below
  the top 100.
- **Disclosure:** these chunks were created while investigating the development questions.

**E6** adds verified native records from our corpus that carry evidence missing from the baseline. Selection
used general rules only, never the expected answers:

| Candidates | Records |
|---|---|
| Checked (verified text and tables) | 10,777 |
| Already covered by baseline records of the same page | 8,824 |
| Exact duplicates of baseline records | 1,201 |
| Office records, skipped | 213 |
| **Selected** | **539** |
| – page missing in the baseline | 23 |
| – document missing in the baseline | 1 |
| – ≥ 50% of its numbers (min. 3) not on the baseline page | 176 |
| – ≥ 50% of its words (min. 20) not on the baseline page | 339 |

- **Content:** warranties 256, declarations of performance 231, FR Info 50, other 2. None come from product
  sheets or catalogues.
- **Citations:** aligned to the baseline's title for the same document.
- **Cost:** 484 vectors reused and 55 re-embedded (8.4 s).
- **Effect:** one added record reaches a top 5; no metric changes.

## Why our corpus is lower (per-question diagnosis)

- **FS-003:** exact-lookup ordering (see E4).
- **FS-032:** in E1 the gold page has no fused hit; its best fused rank is 11. The only gold-page signal is
  dense rank 2, from one of Sid's `product_material` records. Our corpus has no material records.
- **FS-X07, FS-X09, FS-X10:** weaker dense ranks for our gold-page records, for example FS-X07 dense rank 54
  against 5.
  - Our gold pages have fewer, longer records: median 357 tokens against 243.
- **Coverage:** strict verification excludes 9,988 unverified table chunks.
- **Truncation:** 12.1% of our records exceed 1,024 tokens, against 1.9% of the baseline (see
  [technical_findings.md](technical_findings.md)). It does not explain the gold misses: only FS-X01 has
  truncated gold-page records, in both corpora.

## Citation and gold-source checks

- **Citation correctness:** in E1, E2, E3 and E2 without validated facts, 100% of top-5 PDF hits are supported
  by our independent text of the cited physical page (83 or 84 hits each; at least 60% of the hit's tokens on
  that page). Sid's page numbers are correct physical pages.
- **Gold sources:** all 21 gold references resolve in our corpus: right file, valid page, text present.
- **Gold-matching caveat:** the evaluation matches gold files by substring. One gold file name (question
  FS-X08) matches two documents, likely two versions of the same assessment, in both corpora. The evaluation
  was kept unchanged.
- **Superseded documents:** Nitish's superseded-version rule marks 0 records in both corpora, because it only
  compares versions in the same folder.

## Limitations

- 17 questions are too few to detect small differences; one question moves hit@1 by 6 percentage points.
- All runs use the 0.6B model, not Nitish's production 8B model. The ranking between corpora could differ with 8B.
- The category mapping from our D-codes to Nitish's names cannot separate Sid's `test_reports` from other FR Info
  PDFs. Those count as `technical_updates`, which only affects which duplicate copy wins.
