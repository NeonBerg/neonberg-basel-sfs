# Technical report — SFS Product Knowledge Assistant, NeonBerg

A sovereign, multilingual question-answering assistant over SFS flat-roof technical documentation: trusted,
cited answers in DE / EN / FR / IT, built on Apertus v1.5.

- **Challenge partner:** SFS
- **Challenge:** SFS Product Knowledge Assistant - Trusted answers from technical product documentation
- **Event:** On-site Basel
- **Team:** NeonBerg — Nitish (retrieval and answer pipeline, deployment, evaluation), Kushal Deb (document
  processing, OCR corpus, web UI), Sidhartha Sankar Hazarika (corpus extraction, structured product data,
  augmented question set)
- **Repository:** https://github.com/NeonBerg/neonberg-basel-sfs (commit and tag references below)
- **Demo:** `link to video`

## 1. Summary

SFS technicians answer product questions (material numbers, lengths, materials, pull-through values,
compatibility) from 819 documents in several languages, while customers ask in German, French, Italian or English.
The facts sit in tables, numbers must be exact, and old documents contradict new ones. We built a
retrieval-augmented assistant that answers only from the SFS documents, cites document and page in SFS's citation
format for every fact, checks every number in the answer against the cited pages, labels its confidence by rule,
and says clearly when something is *not documented*, *out of scope*, or when it needs to *ask back*. Retrieval
uses open-weight models (Qwen3-Embedding-8B, BM25, exact product-code lookup, Qwen3-Reranker-0.6B) on one GPU;
answers come from **Apertus v1.5 70B** (reasoning variant) through the Swiss CSCS gateway, query rewrites from
**Apertus v1.5 8B**. Answers are deterministic: the same question always yields the same answer and sources.
**Headline results:** answer type 5/5 on the official test set; on 143 held-out generated questions in four
languages, answer type 135/143 with Apertus 70B reasoning (119/143 without), cross-language retrieval top-5 hit
0.96 (every language ≥ 0.87), median response time 3–9 s depending on the answer model.

## 2. Architecture

```
                 login node / app host (internet)                     GPU node, 1x A100 (no internet)
 question ─▶ 1. language detection (lingua: DE/EN/FR/IT)
             2. rule routes: price → "not documented";
                wind-load design for a building → "out of scope"
             3. query rewrite: Apertus 8B → EN + DE + product terms
             4. POST /search ────────────────────────────────────▶ hybrid retrieval over 14,997 records
                                                                    · dense: Qwen3-Embedding-8B (4096-d, exact cosine)
                                                                    · BM25 with a product-code-aware tokenizer
                                                                    · exact lookup: material number / product code
                                                                    · rank fusion → Qwen3-Reranker-0.6B
             5. group hits by page; give whole pages / whole tables ◀── top 60 candidates
             6. Apertus 70B thinking (temperature 0, seed 42): short reasoning, then the answer from numbered
                sources with [n] citations and a TYPE tag (fallback: plain 70B if the reasoning runs away)
             7. code: [n] → SFS citation ("Product Sheet BS-6,1 | EN | V3.01, p. 2"); every number checked
                against the cited pages; confidence label by rule
 answer ◀── answer + sources + "KI Konfidenz: Hoch / Mittel / Niedrig" + response time
```

**Components** (`src/sfs_rag/`, details in [docs/PIPELINE.md](docs/PIPELINE.md)):

| Component | What it does | Runs on |
|---|---|---|
| `build_records` | merges the team's extracted corpora, rebuilt tables and material lists into 14,997 index records, each with an SFS-format citation, normalised product codes, material numbers, language and a `superseded` flag | CPU (GPU job) |
| `tables` | rebuilds 947 PDF tables with Docling (TableFormer; cell text from the PDF text layer, no OCR, no generation); pdfplumber fallback for very large grids; rows become "header: value; …" records | GPU job |
| `embed` | Qwen3-Embedding-8B, 14,997 × 4096 float32 (246 MB NumPy matrix), minutes on one A100 | GPU job |
| `retrieve`, `rerank`, `server` | hybrid search + reranker behind a small HTTP service (`POST /search`) | GPU node |
| `rewrite`, `answer`, `llm` | language, rule routes, rewrite, context building, Apertus answer, number check, confidence | login node |
| `batch` | question file (.xlsx/.jsonl/.txt) → answers, sources, confidence, type, response time (.xlsx + .jsonl) | login node |
| `app` + `ui/` | FastAPI (`/api/ask`, `/api/health`, `/api/examples`) serving a React + Vite UI: single questions, question-file batches with Excel/JSONL export, sources, confidence, per-stage timings | login node, browser via SSH tunnel |

The split between login node and GPU node is forced by the cluster (Cineca Leonardo GPU nodes have no internet);
on one machine with a GPU and network access the same code runs in one process. No vector database is needed at
this scale: exact search over the NumPy matrix takes ~30 ms and gives fixed, reproducible rankings.

**Design choices that mattered most** (each measured, see §6 and PIPELINE.md §9):
- *Tables:* plain PDF text extraction flattens product-range and combination tables into number streams; Docling
  rows, whole-table records and per-material product lists fixed questions such as FS-006 and raised "which
  products are made of X" from 0/16 to 11/16.
- *Whole-page context:* the model sees the whole page (≤ 4,000 chars) or the whole table (≤ 6,000 chars), not
  only the retrieved chunk; facts next to the hit (e.g. tool specification for FS-009) are no longer lost.
- *Deduplication and diversity:* catalogue rows already covered by product-sheet rows (429), duplicate rows (1,247)
  and repeated "combine with" rows (263) are dropped; at most 2 rows per table in front.
- *Superseded documents:* the 2017 catalogue and ETA draft are ranked lower and labelled "OLDER DOCUMENT"; the
  prompt says current sources win (FS-032 no longer quotes the 2017 draft).
- *No translation layer:* the multilingual embedder plus EN/DE query rewrite plus reranker already reach ≥ 0.87
  top-5 in every language; translating the corpus would corrupt codes and tables and still need the originals
  for citations.

**Trust by construction.** Retrieval is exact with fixed tie-breaks. Every LLM call uses temperature 0, seed 42,
and is cached under a hash of the full request, so a repeated question returns the same answer, also across
runs. The model only words the answer: code maps its [n] markers to citations, checks every number against the
cited pages (reporting unsupported numbers), and computes the confidence label: *high* = cited, all numbers found
on cited pages, no OCR-only or superseded source; *low* = no citation or a number not on any cited page.

### Target architecture (mandatory)

**Deployable as (a) on-premise and (c) sovereign Swiss cloud as built; (b) air-gapped with one substitution.**

- **(a) On-premise:** all components are open source or open weights and run on one GPU server plus one
  application host (Python 3.12, PyTorch, FastAPI, static web UI). Index and models are files on disk; no
  vector database or cloud service.
- **(c) Sovereign Swiss cloud:** as demonstrated, the only runtime network dependency is the Apertus v1.5 API on
  the Swiss CSCS / Keera gateway (`LLM_BASE_URL`), operated in Switzerland. Documents, index and embeddings never
  leave the operator's infrastructure; only the question and the retrieved passages are sent to Apertus.
- **(b) Air-gapped:** retrieval, reranking, the index, the API and the UI already run without network access
  (they ran on GPU nodes with no internet). Replacing the gateway URL by a self-hosted Apertus v1.5 (open weights,
  OpenAI-compatible server such as vLLM) removes the last runtime dependency; this was not run in the hackathon.

| | Build time (one-off, needs internet) | Runtime |
|---|---|---|
| Models | Qwen3-Embedding-8B, Qwen3-Reranker-0.6B, Docling models from Hugging Face | local files, offline (`HF_HUB_OFFLINE=1`) |
| Python packages | PyPI, PyTorch index (pinned in `requirements-*.txt`) | local virtualenv |
| UI | npm packages; built once into `ui/dist/` (committed) | static files, no CDN, fonts bundled |
| LLM | — | Apertus v1.5 8B + 70B via CSCS gateway (or self-hosted) |
| Data | SFS dataset download (not redistributed) | local index |

## 3. Use of Apertus

- **Models:** `apertus-v1-5-70b-thinking` for answers (default), `apertus-v1-5-70b` as fallback and for the frozen
  baseline, `apertus-v1-5-8b` for query rewriting (swiss-ai/Apertus-v1.5-70B and -8B).
- **How it is used:** inference (answer generation, query rewriting) and evaluation (comparing answer models on
  the same retrieval).
- **Where it runs:** hosted endpoint, CSCS / Keera gateway (OpenAI-compatible API, `https://gateway.keera.ch/api/v1`),
  configured with `LLM_NAME`, `LLM_BASE_URL`, `LLM_API_KEY`.

**Query rewrite (8B).** The question is rewritten into an English query, a German query and a list of product
terms (JSON); all three are searched in addition to the original question. The 8B is fast (0.7 s for a short reply, measured) and the rewrite
only feeds search, so errors cost recall, not correctness.

**Answer (70B).** The system prompt sets ten rules: use only the numbered sources; cite every fact with [n];
answer in the user's language; give material number and packing unit for every named variant from the matching
table row; say "not documented" and point to the SFS web shop or sales when the documents don't say it; refuse
out-of-scope questions; ask back when the product or variant is not named precisely; prefer current over older
documents; end with a TYPE tag (`answer | not_documented | out_of_scope | clarify`). The context is the grouped
pages and tables, each with its citation.

**Reasoning model.** We compared `apertus-v1-5-70b` with `apertus-v1-5-70b-thinking` on the same retrieval
(143 held-out questions, §6.3). Findings:
1. The thinking model only reasoned when told to; with our long prompt it wrote its reasoning as plain text,
   mostly in English, which put 82 of 143 answers in the wrong language.
2. A fixed output format (`REASONING:` at most 10 lines, `ANSWER:` in the user's language, `TYPE:`) fixed this
   (3 wrong-language answers); code keeps only the answer and stores the reasoning separately for audit.
3. Reasoning improves the *decision* (answer / not documented / ask back / refuse: 119 → 135 of 143), not the
   level of detail (key facts and material numbers stay at the baseline level).
4. In 4 of 147 replies (2.7%) the reasoning ran away (one hit the 4,000-token limit after ~15,000 characters) or
   leaked into the answer. Such replies are answered again by the plain 70B with the baseline prompt
   (deterministic fallback, one extra call).

The thinking model with this format and fallback is the default since 5 Dec, 10:00; `LLM_NAME=apertus-v1-5-70b`
restores the frozen baseline (tag `freeze-v5`). No fine-tuning: 20 question-answer pairs are far too few, a
fine-tuned model could not be served through the gateway, and the measured errors were in retrieval and parsing.

## 4. Data

- **SFS dataset** (provided by SFS Group Schweiz AG for Hack Apertus only; download link in the README): 819 files,
  ~3 GB: 57 product sheets (the most valuable: specifications, product-range tables, material numbers), DE / FR /
  IT catalogues 2025, 101 declarations of performance (19 languages each), 321 technical bulletins 2015–2024,
  227 warranties, operating instructions, ETAs, FM certificates, EPDs, an isoweld pull-through value sheet, 67
  product photos and training-video transcripts. Personal and commercial data were blacked out by SFS.
  **Not redistributable:** documents, extracted text, tables, embeddings and answer caches stay out of the
  repository (`data/`, `artifacts/` are git-ignored); the repository links to the download.
- **Corpora built by the team:** Sidhartha's `sfs-corpus` (19,192 chunks, 374 structured product variants, 51
  materials, 119 pull-through tests) is the index base; Kushal's `verified-corpus` (23,876 chunks incl. 840 OCR
  chunks of scanned pages) is added on top, filtered and ranked lower, and is never the only support for a number.
  Image-only files (70) are not indexed.
- **Questions:** the official practice set (10 training, 10 expert-reviewed extra training, 5 test questions with
  golden answers, must-have facts and source pages) and Sidhartha's augmented set (441 train / 143 test questions
  in four languages, generated deterministically from 17 templates over the structured product data and
  translated; numbers and codes checked against their evidence, no overlap between splits). We added gold source
  pages for the 20 development questions (`eval/dev_gold.json`).
- No human-subject data; no personal data is processed. Questions typed into the demo are logged locally
  (`artifacts/ui_log.jsonl`) for traceability.

## 5. Limitations

- **Index gaps:** the table-of-contents pages of the declarations of performance are not indexed, so "in which
  languages is the DoP available" is answered wrongly (FS-010). 70 image-only files are not indexed; a test with
  Apertus vision invented table numbers, so captioning was deferred.
- **Catalogue vs product-sheet numbers:** the 2025 catalogues and the V3.01 product sheets give different
  numbers for the same variant (e.g. IR2-4,8×200: 486517 vs 2144290). The golden answers use the product-sheet
  numbers; our model sometimes quotes the catalogue number (all 10 material-number misses on the augmented set).
  Which number is current must be confirmed by SFS.
- **Detail:** answers often name the right variant but omit packing unit or a second material number; filling
  these deterministically from the structured variant data is the planned fix.
- **Multi-hop questions** (e.g. FS-X01 "screws and sleeve for TPO on concrete", FS-X09 TIA combination row) and
  the ask-back decision for vague questions (FS-036; membrane not named: 0/4) remain unstable.
- **Response time:** depends on the shared gateway: p95 6 s (70B) / 16 s (70B reasoning) on first call; repeated
  questions come from the cache in ~1 s. On the shared login node, language detection initially added 0.3–6.5 s per
  question (thread oversubscription); fixed by limiting it to one thread (~1 ms).
- **Evaluation:** our automatic scores are proxies (must-have numbers and codes in the answer, gold page cited,
  answer type); 20 development and 5 official test questions are small samples (1–2 questions of noise per run).
  Retrieval rounds were tuned on the augmented train and test questions together, so retrieval numbers on the
  augmented test split are not fully held out; the end-to-end runs are.
- **Not tested:** a self-hosted Apertus (air-gapped mode), concurrent users (the GPU server handles one query at a
  time by design), documents other than the provided dataset.

## 6. Results

### 6.1 Retrieval across languages

Augmented questions, gold = evidence chunk, top-5 hit with query rewrite + reranker:

| | all | DE | EN | FR | IT |
|---|---|---|---|---|---|
| all 382 answerable (train + test) | **0.93** (top-10 0.98) | 0.95 | 0.93 | 0.91 | 0.91 |
| test split, 92 answerable | **0.96** (top-10 0.98) | 0.97 | 0.96 | 0.87 | 1.00 |

The embedder alone scores the same in every language; the language gap sits in BM25 (keywords), and the reranker
closes it.

### 6.2 Official test set (5 questions, frozen version, never tuned on)

Answer type **5/5** in all runs; median 5.5 s, max 15.9 s (70B baseline). Content: FS-007 partial (15 mm correct,
misses two handling notes), FS-010 wrong (index gap, §5), FS-019 partial (correctly "no EAN", quotes the catalogue
number), FS-029 partial (correctly "no 2.0 mm entry"; answered in French only with the reasoning model), FS-038
partial (correctly "320 mm does not exist", lists the lengths, misses the 300 mm material number).

### 6.3 Augmented test set (143 held-out questions, 4 languages)

| | Apertus 70B (frozen `freeze-v5`) | **Apertus 70B thinking + format + fallback (default)** |
|---|---|---|
| answer type correct | 119/143 | **135/143** |
| answer in the wrong language | 18 | **3** |
| asks back when the length is not given | 0/6 | **5/6** |
| translated questions | 11/15 | **15/15** |
| refusals (stock, price, EAN) | 12/17 | **16/17** |
| key facts in the answer | 0.58 | 0.57 |
| material number right | 21/31 | 22/31 |
| gold page cited | 74/98 | 74/98 |
| response time p50 / p95 | 3.0 s / 6.2 s | 8.7 s / 16.2 s (8 questions in parallel on the shared gateway) |

Strong with both models: reverse lookup material number → product 13/13, material 13/13, length range 6/6,
pull-through values 16/19.

### 6.4 Development set (20 questions, used for tuning)

Answer type 17–19/20 across rounds; key facts 0.52 → 0.62; gold page cited 6/17 → 7/17 (8/17 counting an
equivalent page holding the same facts); p50 4.0 s, p95 16.8 s (frozen version). Fixed for good: FS-006 (pre-drilling
"required"), FS-009 (5/5 facts), FS-032 (no longer quotes the 2017 draft), FS-X07 (8 → 10/14 facts).

## 7. Reproducibility

- **Hardware:** Cineca Leonardo Booster: one NVIDIA A100 64 GB for embedding and the retrieval server; a login node (or any host with internet) for the answer step and
  the web app. Development also on NHR@FAU Alex (A100).
- **Software:** Python 3.12, PyTorch (CUDA 12.6 wheels), versions pinned in `requirements-pipeline.txt` and
  `requirements-docling.txt`; UI dependencies pinned in `ui/package-lock.json` (build committed in `ui/dist/`).
- **Runtime:** table rebuild ~15 min of GPU time (resumable job), records + embeddings + retrieval eval 7–12 min
  GPU, retrieval server start ~3 min, answers 1–20 s per question.
- **Determinism:** exact retrieval with fixed tie-breaks; LLM temperature 0, seed 42, request-hash cache
  (`artifacts/llm_cache.jsonl`); corpora fetched at pinned commits (`scripts/fetch_corpus.sh`).
- **Commits:** frozen evaluation version: tag `freeze-v5`; submission: `main` (reasoning model default). The
  baseline numbers are reproduced with `LLM_NAME=apertus-v1-5-70b`.

```bash
bash scripts/setup_env.sh && bash scripts/fetch_corpus.sh          # venv, models, corpora (login node)
sbatch jobs/tables_cineca.sbatch                                    # optional: Docling tables
sbatch jobs/embed_cineca.sbatch                                     # records + embeddings + retrieval eval
sbatch jobs/serve_cineca.sbatch                                     # retrieval server (GPU)
PYTHONPATH=src .venv/bin/python -m sfs_rag.answer "Bis zu welcher Länge gibt es die BS-6,1?"
PYTHONPATH=src .venv/bin/python -m sfs_rag.batch questions.xlsx     # answers + sources + response times
PYTHONPATH=src .venv/bin/python -m sfs_rag.eval_answers --set dev|test|aug-test
PYTHONPATH=src .venv/bin/python -m sfs_rag.app                      # web UI on 127.0.0.1:8800
```

Full setup notes for Cineca (Python 3.12 via uv, Hugging Face download settings, Slurm queues) are in
[docs/PIPELINE.md](docs/PIPELINE.md) §5; result files are written to `artifacts/` (git-ignored).

**Path to SFS integration.** The same pipeline behind an internal API; documents re-indexed incrementally (record
ids and embedding hashes are deterministic); vectors and metadata into pgvector or Databricks Vector Search
unchanged; Apertus via the CSCS gateway or self-hosted; structured product data from the material master would
replace parsed product-range tables and settle the catalogue-vs-sheet number question.

## License

Creative Commons Attribution 4.0 (CC-BY-4.0). All HackApertus projects are open-sourced.

## References

1. Swiss AI Initiative. *Apertus v1.5* (8B, 70B). https://huggingface.co/swiss-ai/Apertus-v1.5-70B
2. Qwen Team. *Qwen3-Embedding-8B* and *Qwen3-Reranker-0.6B*. https://huggingface.co/Qwen
3. Docling (TableFormer table structure recognition). https://github.com/docling-project/docling
4. bm25s: fast lexical search in Python. https://github.com/xhluca/bm25s
5. Lingua language detector. https://github.com/pemistahl/lingua-py
6. Hack Apertus Basel, SFS challenge description and practice set: `challenge_description.md`, `practice_set/`.
