# Results (sanitized aggregates)

| File | Content |
|---|---|
| `retrieval_summary.json` | hit@1/3/5/10, MRR, facts@5 and latency for E1–E6 (plus reference rows for BM25 only and Nitish's documented 8B run) |
| `retrieval_per_question.json` | Per question ID: fused, dense, BM25 and exact rank of the gold page (null = not in top 10) and facts@5 |
| `record_builds.json` | Record counts, filters, duplicates, categories, languages, product coverage, E5/E6 candidate statistics |
| `embedding_runs.json` | Throughput, peak VRAM and RAM, cache tests, token truncation, environment |
| `citations_and_gold.json` | Citation support of top-5 hits; gold-source consistency |
| `dev_fact_coverage.json` | Development-fact coverage, region OCR and pixel-ink results, validation pack sizes |

These files contain question IDs only: no question or answer text, document text, file names, titles or paths.
