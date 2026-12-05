# Technical findings

## 1. Extraction corrections (corpus v2, `dc9ae4f`)

An external audit of corpus v1 (`3e5ad5a`) was checked against the source PDFs and against Sid's independent
pipeline. Four issues were real errors in our corpus:

| Audit issue | Before (`3e5ad5a`) | After (`dc9ae4f`) | Root cause and fix |
|---|---|---|---|
| Cells in "verified" tables with characters out of order | 110 confirmed (sample) | 108 corrected; 8 remain unverified | pdfplumber sorts characters by position inside a cell, which scrambles some PDFs. Corpus-wide: 6,522 cells in 1,601 tables across 91 documents. Fix: use pdfium's reading order when it has the same characters, and accept the correction only if every line appears in the page text. |
| Article numbers missing from text on "ok" product-sheet pages | 371 of 374 present | 374 of 374 | A line in a table's area was dropped when its characters appeared anywhere in the table. A line now joins a table only if every word is in the cells. |
| Chunks over 768 tokens | 2,192 (max 16,083) | 0 (max 768) | Captions, headers and footnotes had no size budget. 1,237 single oversized rows are now split into row records that repeat the identifier and column headers. |
| Tables "verified" without a detected header | 493 | 0 | A table is verified only if every cell strictly agrees with an independent pdfium read **and** a header was detected. |

Further changes:
- **Strict cell comparison:** keeps digits, decimal separators, signs, ranges and symbols, and ignores only
  whitespace and dash variants.
- **Hidden control character:** pdfium's line-break hyphen marker (U+0002) had leaked into 3,231 chunks and was
  removed.
- **Text-coverage metric:** now token-based and in reading order. Only 4 pages are below 0.995 (minimum 0.957).
- **Changed chunk IDs:** listed in `verified-corpus/changelog_v2.json`, so the index can be updated incrementally.

| Change | Chunks |
|---|---|
| Removed | 83 |
| Added | 9,140 |
| Text changed | 8,328 |
| Status changed only | 506 |
| Unchanged | 14,959 |

**Sid's variants:** all 374 are imported with provenance and re-checked against the source page:
- article number on the cited page: 374 of 374
- length in the article's row: 326 of 326
- pack quantity in the article's row: only 120

The other 254 pack quantities are marked unconfirmed and are never treated as verified.

## 2. Manual validation (`8af5279`)

- **Selection:** a local review pack covered the development-question pages:
  - lines with facts present only in unverified text
  - pixel-ink symbol cells that are empty in the corpus tables
  - unverified tables
- **Import:** `src/data_processing/import_validated_facts.py` adds approved items as a separate shard: 4 fact
  chunks (`content_type: validated_fact`) and 1 overlay record.
- **Overlay rule:** a corrected table never promotes the original. The overlay marks it
  `superseded_by_manual_correction` and points to the replacement.
- **Disclosure:** these facts were selected through the development questions, so they are reported separately
  in every comparison.

## 3. Exact lookup ordering (Nitish's `Retriever.exact`)

`exact()` appends `by_product[p][:k*4]` (200 records) for each product in the query, then sorts the hits so
that variant rows and product sheets come first. The sort only sees the first 200 records in record-ID order.

- **Effect:** the outcome depends on how IDs sort.
  - Baseline: FS-003's product list has 217 records and the first variant is at position 24.
  - Our corpus: 479 records, first variant at position 462, so the variants are cut.
- **Fix (local, opt-in in `smoke_eval.py --exact-fix`):** collect the full lists, sort, then cut to k.
- **Result:** neutral for the baseline; FS-003 moves from rank 9 to 2 for our corpus.
- **Recommendation:** adopt it in the pipeline; this is Nitish's decision.

## 4. Token truncation

Embedding uses `max_seq_length = 1024`. Measured with the Qwen3 tokenizer:

| Records | p50 tokens | p95 | max | > 1024 tokens | Tokens cut |
|---|---|---|---|---|---|
| E1 baseline (Sid) | 243 | 708 | 1,452 | 189 (1.9%) | 24,599 |
| E2 ours | 357 | 1,280 | 2,695 | 1,353 (12.1%) | 422,479 |
| E3 ours + OCR | 346 | 1,266 | 2,695 | 1,416 (11.9%) | 429,368 |

- **Cause:** our chunker limits chunks to 768 tokens, estimated as characters / 4. Number-heavy and multilingual
  table text produces far more real tokens than that estimate.
- **Effect:** BM25 still sees the full text; dense vectors lose the tail.
- **Fix (not applied, needs re-chunking and re-embedding):** size chunks with the embedding model's tokenizer,
  leaving room for the title line.

## 5. Other pipeline observations

- `build_records` reads only the OCR chunks of our corpus: 840, all unverified, 838 of them identical between
  `3e5ad5a` and `dc9ae4f`. Our 21,765 verified native chunks are not used.
- Unverified OCR is retrievable by default, with only a ×0.8 penalty (715 of ours and 120 of Sid's records).
- The superseded-version rule groups versions only within one folder, so it marks 0 records in both corpora.
- `Retriever.dense()` fails on indexes with fewer than 100 records.
- `eval_retrieval.main()` always calls the LLM gateway for query rewrites.
- The embedding cache is discarded silently when the model name changes.
- **Sid's latest commit (`d260ac6`):**
  - The corpus files are unchanged from `faa0048`.
  - It adds a generated practice set whose **test split contains 15 translations of the 5 held-out test
    questions** with their expected answers. That split must not be used for development or evaluation.
  - The train split (441 items) contains no items derived from held-out questions.

## 6. Development-fact coverage

Checkable facts are the numbers and product codes taken from the 20 permitted questions' must-have facts and
reviewed answers. The expected page is the gold page for training questions, otherwise the best-overlap page.

| Status | Facts |
|---|---|
| In verified native text on the expected page | 64 |
| Only in unverified native chunks | 3 |
| Not on the expected page | 16 |
| – other page, same document | 5 |
| – other document | 7 |
| – in no extracted form (computed or image-only) | 4 |

- **Region OCR:** on the 16 candidate pages it recovers 0 of the 16 missing facts and 2 of the 3
  unverified-only ones.
- **Implication:** answers need evidence from several pages and documents, so multi-page retrieval matters more
  than more extraction.
