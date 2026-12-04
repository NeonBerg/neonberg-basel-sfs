# NeonBerg experiments: data processing and retrieval

Hack Apertus Basel 2026, SFS Product Knowledge Assistant, data workstream (branch `feature/data-retrieval`).
This folder records what we tried on 4–5 December 2026, what we measured, and what we concluded,
including the negative results.

All numbers come from existing runs. Nothing in this folder contains document text, question or answer
text, held-out data, model weights, embedding arrays, credentials or local paths.

## Contents

| File | What it covers |
|---|---|
| [corpus_comparison.md](corpus_comparison.md) | E1–E6: our corrected corpus against Sid's corpus inside Nitish's retrieval pipeline |
| [local_embedding.md](local_embedding.md) | Running Nitish's pipeline on a laptop GPU with Qwen3-Embedding-0.6B: setup, performance, cache tests, comparison with the 8B run |
| [technical_findings.md](technical_findings.md) | Extraction corrections, verification, manual validation, the exact-lookup ordering issue, token truncation |
| [ocr_experiments.md](ocr_experiments.md) | Tesseract OCR recovery, the 30-page accuracy study, region-based table OCR, pixel-ink marks, limitations |
| [vlm_experiment.md](vlm_experiment.md) | Qwen2.5-VL-7B (4-bit, local) on a rotated combination table: stopped |
| [presentation_notes.md](presentation_notes.md) | Statistics, findings, contributions and decisions for the pitch and report |
| [results/](results/) | Sanitized aggregate results (JSON) |
| [scripts/](scripts/) | Local adapters, evaluation harness, Windows setup scripts, OCR/VLM prototypes |

## Conclusions

1. **Our corrected corpus does not beat Sid's corpus as the index base.** It used the same embedding model,
   retrieval code and 17 gold-referenced development questions, and scored lower:
   - Sid baseline: hit@1 6, MRR 0.375, facts@5 10/16
   - our verified corpus (E2): hit@1 4, MRR 0.286, facts@5 8/16
   - E2 without the 4 development-guided validated facts: hit@1 3, MRR 0.224

   Sid's corpus remains the index base.
2. **Adding our OCR changes nothing on the development set.** E3 equals E2, and no OCR record reaches a top 5.
   OCR stays unverified and out of default retrieval.
3. **Complementing Sid's corpus with our evidence is neutral.** Neither the 4 validated facts (E5) nor 539
   verified native records with novel evidence (E6) changes a metric. E6 consists almost entirely of warranties
   and declarations of performance; for product sheets and catalogues, Sid's corpus already contains what ours has.
4. **The exact-lookup cut-off is a real pipeline issue but not the deciding factor.** Product lists are cut to
   200 records in ID order before variant rows are preferred. Sorting first (E4) fixes one question for our
   corpus and is neutral for Sid's.
5. **Our main data-processing weaknesses:**
   - 12% of our records exceed the 1,024-token embedding limit, because chunk sizes were estimated as characters / 4.
   - Our chunks are coarser than Sid's.
   - We have no structured material records.
   - Strict verification excludes 9,988 unverified table chunks.
6. **The missing development facts are mostly not an extraction problem.** Of 83 checkable facts, 64 are on the
   expected page in verified text. The 16 that are not are on other pages (5), in other documents (7) or in no
   extracted form (4). Region-based OCR recovers none of the 16. Multi-page and multi-document retrieval
   matters more than further extraction.
7. **Qwen3-Embedding-0.6B is our local backup, not a replacement.** It runs Nitish's pipeline on an 8 GB laptop
   GPU:
   - 10,012 records in 11 minutes, 1.6 GB VRAM (allocated)
   - hit@10 8/17, versus 8/17 in Nitish's documented 8B run on an A100

   The 8B model (about 16 GB in bf16) does not fit locally.
8. **The local vision-language model was discontinued.** Qwen2.5-VL-7B (4-bit) degenerated on a dense rotated
   combination table and detected 0 of 42 symbol marks. Region-based Tesseract with pixel-ink detection works better.

## Rules we kept

- The held-out test questions and the generated augmented test split were never used.
- No LLM API calls in any experiment, and no fine-tuning.
- Nitish's and Sid's branches were not modified; all pipeline runs used a detached local worktree.
- Baseline artifacts were preserved; every experiment wrote to its own folder.
- Disclosure: the 4 manually validated fact chunks (commit `8af5279`) were created while investigating the
  development questions. Results are reported with and without them.

## Commits on this branch referenced here

| Commit | Content |
|---|---|
| `3e5ad5a` | Full corpus + OCR recovery (840 unverified OCR chunks) + image metadata |
| `dc9ae4f` | Corpus v2: strict cell verification, reading-order correction, chunk limits, header-gated table status, imported variants |
| `8af5279` | Manually validated facts (4 chunks) + validation overlay |
