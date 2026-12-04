# Presentation notes (data workstream)

Short, citable points for the pitch deck and the technical report. The details are in the linked files.

## Dataset and corpus in numbers

- **Dataset:** 819 files, of which 620 unique PDFs with 8,258 pages, plus spreadsheets, Word files, slides,
  transcripts and 144 images.
- **Corpus (`verified-corpus/`, published with organiser approval):**
  - 652 documents and 32,937 chunks, 21,765 of them verified
  - 5,521 tables
  - 374 product variants (re-validated) and 4 manually validated facts
- **Every chunk carries:**
  - the physical PDF page or office locator
  - verification status and provenance
  - an OCR flag
  - Nitish's 11 interface keys
- **Verification:** a table is verified only if every cell strictly agrees with a second, independent PDF reader
  and a header is detected. The published corpus verifies with 0 errors, and the 19 synthetic regression tests pass.
- **Audit corrections in corpus v2:**
  - 6,522 scrambled table cells fixed
  - article numbers on product sheets 371 → 374 of 374
  - chunks over the size limit 2,192 → 0
  - tables verified without a header 493 → 0

## Results to show honestly

| | hit@1 | hit@5 | hit@10 | MRR | facts@5 |
|---|---|---|---|---|---|
| Sid's corpus (index base) | 6 | 7 | 8 | 0.375 | 10/16 |
| Our verified corpus | 4 | 6 | 7 | 0.286 | 8/16 |
| Sid's corpus + our validated and novel evidence | 6 | 7 | 8 | 0.375 | 10/16 |

All three rows use Qwen3-Embedding-0.6B locally, the same hybrid retrieval and 17 development questions.

**Message:** strict verification gives trustworthy evidence, but it doesn't by itself improve retrieval. What
helps answers is fine-grained chunks, structured product records and multi-page retrieval. So we chose Sid's
corpus as the index base and kept ours as the verified evidence and citation layer.

## Findings worth a slide

1. **Most missing answer facts aren't an extraction problem.** Of 83 facts, 64 are on the expected page in
   verified text; the 16 that aren't are on other pages, in other documents, or computed. OCR recovers none of them.
2. **Citations are reliable.** 100% of top-5 hits in every run are supported by an independent read of the cited
   physical page.
3. **Exact lookup had a hidden ordering bug.** Product lists were cut to 200 by record ID before variant rows
   were preferred. Sorting first is neutral for the baseline and fixes one question for our corpus.
4. **Characters ÷ 4 is not a token count.** 12% of our chunks exceed the embedding limit once measured with the
   real tokenizer. Chunk with the model's tokenizer.
5. **Choose OCR by page type.** No single Tesseract setting is best: sparse-text mode helps scans and hurts
   reading order on vector pages. Pixel-ink detection recovers symbol marks in combination tables (26% → 56% of
   cells with content on the densest page).
6. **A 7B vision model failed on dense rotated tables.** It degenerated and found 0 of 42 marks, so we stopped,
   as planned beforehand.
7. **The whole pipeline runs on a laptop.** With Qwen3-Embedding-0.6B: 10,012 records in 11 minutes, 1.6 GB of
   VRAM, retrieval in about 70 ms. This is our sovereign local fallback.

## Architecture decisions

- **Index base:** Sid's fine-grained corpus with structured variants and material records. Our OCR is added
  unverified with a penalty, and should be excluded from default retrieval.
- **Evidence:** our verified corpus provides strict cell-level verification, physical-page citations, a
  validation overlay and the change log for incremental re-indexing.
- **Embeddings:** Qwen3-Embedding-8B on the cluster in production; 0.6B as the local backup, in its own artifact
  folders and never mixed with 8B vectors.
- **Generation:** Apertus v1.5 answers only from retrieved pages.
- **Honest boundaries:** OCR and model output stay unverified until a person validates them. Manual corrections
  guided by development questions are disclosed and reported separately.
- **Held-out data:** the 5 test questions and the generated augmented test split were never used.

## Team contributions (data workstream)

- **Dataset investigation:** category mapping, the shared PDF engine, the verification checker and synthetic
  tests.
- **Full-corpus extraction:** 620 PDFs and 32 office or transcript files, office extractors, OCR recovery and
  image metadata.
- **Corpus v2:** audit-driven corrections with a published change log, and re-validated product variants.
- **Manual validation:** the workflow plus the shard and overlay that hold the validated facts.
- **Local reproduction of the retrieval pipeline:** Windows scripts, a 0.6B backup, cache and hardware
  measurements, and corpus experiments E1–E6.
