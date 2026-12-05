# NeonBerg × SFS: Product Knowledge Assistant: project summary

Material for the pitch deck (≤ 10 slides), the technical report (≤ 6 pages) and the demo video (≤ 2 min).
Status: **Sat 5 Dec 2026, ~09:45 CET**; submission 14:30, pitch 15:00–17:00 (Hack Apertus Basel).
Technical details and run commands: [`PIPELINE.md`](PIPELINE.md). Data plan review: [`data_workflow_review.md`](data_workflow_review.md).

---

## 1. One-line pitch

**A sovereign, multilingual assistant that answers SFS flat-roof fastening questions from 819 SFS documents
(DE / EN / FR / IT), cites document and page for every fact, and says clearly when something is not documented.
It runs on Swiss Apertus models and open-weight retrieval models on a European HPC GPU, with no cloud service.**

SFS's own guidance: *"Simple, cited and honest beats fancy."* That is the design rule throughout.

---

## 2. The challenge

| | |
|---|---|
| Task | Answer real product questions (material numbers, lengths, materials, pull-through values, compatibility) from SFS documents, with sources, in the user's language |
| Answer types | **Answer** · **Not documented** (prices, EAN, stock) · **Out of scope** (wind-load design, insulation) · **Clarifying question** (product not named precisely) |
| Scoring (SFS mentor + AI judge, hidden final set) | answer correctness, source-reference accuracy, handling of uncertainty, response time |
| Jury criteria | answer quality and traceability, robust document handling, usability, reproducible sovereign deployment, feasibility of SFS integration |
| Deliverables | public repo · technical report ≤ 6 pages (PDF) · demo video ≤ 2 min · pitch deck ≤ 10 slides (PDF) |
| Practice data | 10 training + 10 extra training (expert-reviewed) + 5 test questions with golden answers, must-have facts, must-not-say facts and source page |

## 3. The data: 819 files, 3 GB

| Folder | Files | Notes |
|---|---|---|
| Product Sheets | 57 (213 pp) | **most valuable**: specs, product-range tables, material numbers |
| Catalogues DE / FR / IT | 3 (590 pp) | different editions, different page numbers |
| Declarations of Performance | 101 (2,121 pp) | 19 languages per file |
| FR Infos 2015–2024 | 321 | technical bulletins, some superseded ("FR" = Flat Roof, not French) |
| Warranties | 227 | near-identical, low value |
| Operating instructions, ETAs, FM certificates, EPDs, hardboard recommendations | 38 | multilingual manuals, approvals |
| isoweld pull-through values | 1 xlsx | values per membrane (PVC / TPO / EPDM) |
| FR Images | 67 | product photos (not indexed yet) |

**What makes it hard**
- Questions in DE/FR/IT, while most product sheets are English only.
- The key facts sit in **tables** (product ranges, combination tables), which normal PDF text extraction flattens.
- Article numbers repeat across many catalogue pages; the right answer cites the product's own table.
- Code spellings vary (`BS-6,1` vs `BS-6.1`, `×` vs `x`).
- Old documents (2017 catalogue, ETA draft) contradict current ones.
- **The 2025 catalogues and the V3.01 product sheets give different numbers for the same variant**
  (e.g. IR2-4,8×200: catalogue 486517, product sheet 2144290). The golden answers use the product sheet numbers.
  **Question for SFS: which number is current?**

## 4. Team and work split

| Branch | Who | Content |
|---|---|---|
| `feature/data-retrieval` | Kushal | shared PDF engine, `verified-corpus` (23,876 chunks incl. 840 OCR chunks), team workflow |
| `feat/sfs-corpus-pipeline` | Sid | `sfs-corpus` extractor: 19,192 chunks, **374 product variants**, 51 materials, 119 pull-through tests; generated + translated practice questions (augmented set) |
| `feature/pipeline` | Nitish | retrieval + answer pipeline (`src/sfs_rag/`), Cineca jobs, evaluation, docs |

Sid's corpus is the index base (complete, clean, product tags, structured variant rows); Kushal's OCR fills
scanned pages and is ranked lower.

---

## 5. Architecture

```
                 login node (internet)                                GPU node, 1× A100 (no internet)
 question ─▶ 1. language detection (lingua: DE/EN/FR/IT)
             2. rules: price → "not documented",
                wind load for a building → "out of scope"
             3. query rewrite: Apertus 8B → EN + DE + product terms
             4. POST /search ─────────────────────────────────────▶  hybrid retrieval over 10,012 records
                                                                     · dense: Qwen3-Embedding-8B (4096-d, brute force)
                                                                     · BM25 with code-aware tokenizer
                                                                     · exact lookup: material no. / product code
                                                                     · RRF fusion → reranker Qwen3-Reranker-0.6B
             5. group hits by page, show whole page / whole table ◀─ top 60 candidates
             6. Apertus 70B thinking (temperature 0, seed 42): short reasoning, then the answer from numbered sources,
                [n] citations, TYPE tag (fallback: plain 70B if the reasoning runs away)
             7. code: [n] → SFS citation ("Product Sheet BS-6,1 | EN | V3.01, p. 2"),
                every number checked against the cited pages, confidence label by rule
 answer ◀─  answer + sources + "KI Konfidenz: Hoch / Mittel / Niedrig" + response time
```

**Sovereign deployment**
- LLM: **Apertus v1.5** (8B for query rewriting, 70B thinking for answers) via the CSCS / Keera gateway (Swiss).
- Retrieval models: open weights (Qwen3 embedding + reranker), served on our own GPU.
- **No vector database, no cloud service:** 10k × 4096 vectors are a 164 MB NumPy matrix searched in ~30 ms.
  For SFS integration the same vectors go into pgvector / Databricks Vector Search unchanged.
- Runs on Cineca Leonardo (EuroHPC). The split (retrieval on a GPU node, LLM calls from the login node) is forced
  by the cluster: GPU nodes have no internet. On one machine with GPU + internet it runs as one process.

**Index (`build_records`)**: Sid's chunks + filtered OCR + rebuilt tables + material lists → **10,012 records**
(EN 5,626, DE 2,147, IT 981, FR 572). Each record carries an SFS-format citation, normalised product tags,
material numbers and a `superseded` flag for old documents.

**Tables (5 Dec):** Docling (TableFormer) rebuilds 947 PDF tables with cell text from the PDF text layer (no
OCR, no generation); pdfplumber fallback for very large grids. Each table becomes row records
("header: value; …"), a whole-table record and, for material matrices, per-material product lists.

## 6. Determinism, traceability and honesty

SFS asked for answers that do not change between runs. What we built:
- Retrieval is exact (brute-force cosine, fixed tie-breaks): same question → same sources.
- Every LLM call: temperature 0, fixed seed, cached under a hash of the full request
  (`artifacts/llm_cache.jsonl`): same question → same answer, also across runs and machines.
- **Confidence is computed, not asked from the model:** high = cited, every number in the answer found on a
  cited page, no OCR or superseded source; low = no citation or a number not on any cited page.
- Every number in the answer is checked against the cited pages; unsupported numbers are reported.
- Superseded documents are labelled "OLDER DOCUMENT" in the context and lose against current sources.
- Rule-based routes for prices (→ not documented) and building wind-load design (→ out of scope) in all four languages.

## 7. Key decisions

| Decision | Why |
|---|---|
| Qwen3-Embedding-**8B**, not 0.6B | cross-language retrieval (DE/FR/IT questions vs EN sheets) matters most; minutes of GPU time |
| No translation layer | the multilingual embedder + EN/DE query rewrite + reranker reach 0.91–0.97 top-5 in every language; translating the corpus would corrupt codes and tables and still need originals for citations |
| No generator fine-tuning | 20 Q&A pairs are far too few; a fine-tuned model can't be served through the gateway; errors were in retrieval and parsing |
| Hybrid retrieval with exact lookup | material numbers and product codes must match exactly; dense search alone misses them |
| Whole page / whole table as context | the model saw only the retrieved chunk and missed facts on the same page (e.g. FS-009 battery spec) |
| Structured facts from `variants.jsonl` | material number + packing unit per variant, verified for all 17 BS-6,1 lengths |
| Test set never used for tuning; version frozen before the test run | honest final numbers (git tag `freeze-v5`) |

## 8. Timeline

| When | Step |
|---|---|
| 4 Dec, day | challenge deep dive with SFS; dataset download; team data plan review (6 of 15 folder categories were mislabelled) |
| 4 Dec, evening | index records (Sid + Kushal), gold labels for 20 dev questions, 8B embeddings on Cineca, hybrid retrieval + query rewrite, Apertus answer step, retrieval server, batch runner, end-to-end eval |
| 5 Dec, early | Docling tables, whole-page context, material lists, dedup, superseded documents, cross-language eval on 382 generated questions (3 improvement rounds) |
| 5 Dec, 08:15 | freeze (`freeze-v5`), final runs on the official test set (5) and Sid's held-out augmented test set (143) |
| 5 Dec, 08:45–09:40 | reasoning experiment with `apertus-v1-5-70b-thinking` (3 runs, see §9.4) |

---

## 9. Results

### 9.1 Retrieval: cross-language (Sid's generated questions, gold = evidence chunk)

Top-5 hit with query rewrite + reranker:

| | all | DE | EN | FR | IT |
|---|---|---|---|---|---|
| all 382 (train + test) | **0.93** (top-10 0.98) | 0.95 | 0.93 | 0.91 | 0.91 |
| test split only, 92 answerable | **0.96** (top-10 0.98) | 0.97 | 0.96 | 0.87 | 1.00 |

The embedder alone scores the same in every language; the language gap is in BM25 (keywords) and the reranker
closes it. Caveat: retrieval rounds were measured on train + test together, so the test split is not fully held out
for retrieval. The end-to-end runs below are.

Improvement rounds (all 382): v1 0.92 → round 1 (tables) 0.89 → round 2 (dedup, drafts) 0.91 → round 3 (diversity,
row lines) **0.93**; material lists 0/16 → 11/16; length ranges 18/24.

### 9.2 End-to-end on the 20 development questions (tuning set)

| | answer type | key facts | gold page cited | p50 / p95 |
|---|---|---|---|---|
| ans-v2 (4 Dec) | 19/20 | 0.52 | 6/17 | 5.4 s / 25 s |
| round 3 = frozen `freeze-v5` | 17/20 | 0.62 | 7/17 (8/17 incl. equivalent page) | 4.0 s / 16.8 s |

Fixed for good: FS-006 (Knauf "required"), FS-009 (5/5 facts), FS-032 (no longer quotes the 2017 draft), FS-X07.
Numbers on 20 questions move by 1–2 per round (noise); the 382 generated questions are the steadier signal.

### 9.3 Final test runs (frozen version, never tuned on)

**Official test set (5 questions):** answer type **5/5**, p50 5.5 s, max 15.9 s.

| ID | Question | Verdict |
|---|---|---|
| FS-007 (DE) | minimum distance sleeve tip to substrate | **partial:** 15 mm correct; misses "use depth stop" and "don't run the driver while piercing" |
| FS-010 (EN) | languages of the BS-6,1 DoP | **wrong:** says 4 languages instead of 19; the DoP's table of contents (pp. 1–2) is not in the index |
| FS-019 (EN) | EAN / GTIN of BS-6,1×80 | **partial:** correctly "no EAN"; quotes catalogue art. no. 1747689 instead of product sheet 2155013; no web-shop pointer |
| FS-029 (FR) | pull-through value, PVC 2.0 mm | **partial:** correctly "no 2.0 mm entry"; answered in English; lists N values of other membranes |
| FS-038 (DE) | material no. BS-6,1×320 | **partial:** correctly "320 does not exist", lists lengths; misses 300 mm material no. 2156413 |

**Augmented test set (Sid's 143 held-out generated questions, 4 languages, 17 templates):**

| | result |
|---|---|
| answer type correct | **119/143** (DE 38/44, EN 29/34, FR 24/32, IT 28/33) |
| gold page cited | 74/98 answerable |
| response time | p50 **3.0 s**, p95 6.2 s, max 14.8 s |
| strong | reverse lookup (material no. → product) 13/13, material 13/13, length range 6/6, pull-through 16/19 |
| weak | clarifying questions **0/10** (lists all variants instead of asking back) · material numbers 21/31 (all 10 misses quote the catalogue number) · 16–18 non-English questions answered in English · 6 "not documented" answers tagged as answers |

### 9.4 Reasoning experiment: does `apertus-v1-5-70b-thinking` help?

Same retrieval, same prompt rules; only the answer model changes. Three runs on the 143 augmented questions:

| | frozen (70B) | thinking, 1st try | **thinking + output format** |
|---|---|---|---|
| answer type correct | 119/143 | 136/143 | **135/143** |
| answer in the wrong language | 18 | 82 | **3** |
| reasoning leaked into the answer | ~4 | 84 | 4 (now caught by fallback, see below) |
| clarify, length not given | 0/6 | 4/6 | **5/6** |
| clarify, membrane not given | 0/4 | 2/4 | 0/4 |
| translated questions | 11/15 | 14/15 | **15/15** |
| refusals, stock, price, EAN | 12/17 | 15/17 | **16/17** |
| key facts in the answer | 0.58 | 0.69* | 0.57 |
| material number right | 21/31 | 25/31* | 22/31 |
| gold page cited | 74/98 | 79/98 | 74/98 |
| response time p50 / p95 | 3.0 s / 6.2 s | 6.9 s / 57 s | 8.7 s / 16.2 s** |

\* inflated: the leaked reasoning listed extra numbers, which the fact check counted.
\** measured with 8 questions in parallel on the shared gateway; one at a time is somewhat faster.

Official 5: answer type 5/5 in all three runs; with the format FS-029 is answered in French; FS-010 still wrong (index gap).

**What we learned**
1. The thinking model **only reasons when told to.** With our system prompt it answered directly in all 30 first
   answers (no `<|inner_prefix|>` reasoning block). An instruction "reason step by step" switches it on.
2. With a long prompt it does not use its hidden reasoning block; it writes the reasoning as plain text, mostly
   in English, before the answer. That broke the answer language (82 wrong) and showed reasoning to the user.
3. **Fix:** a fixed output format (`REASONING:` ≤ 10 lines, then `ANSWER:` in the user's language, then the TYPE
   tag); code keeps only the answer and stores the reasoning separately (`reasoning` field, useful for audit).
4. Result: reasoning mainly improves the **decision** (answer / not documented / ask back / refuse: +16 questions,
   every language better), not the **level of detail** (facts and material numbers stay at the frozen level).
5. **Runaway reasoning:** for one question (AUG-TE-0004, "material number of the RP48n?", no length given) the model
   went back and forth ("the user probably means the 80 mm… or should I list all…") for ~15,000 characters and hit
   the 4,000-token limit without writing an answer; 76 s. A stray "Answer:" line inside that reasoning was parsed as
   the answer. In 3 more replies the reasoning ended up in the answer part. **4 of 147 replies (2.7%)**.
   Fix (after the run, numbers above not re-run): a reply over 8,000 characters, without an answer, or with
   reasoning in the answer is answered again by the normal 70B with the frozen prompt (deterministic fallback;
   costs one extra call, ~3–5 s).

**Decision (5 Dec, ~10:00): the thinking model with the output format + fallback is now the default answer model**
(`APERTUS_MODEL=apertus-v1-5-70b-thinking`; `apertus-v1-5-70b` restores the frozen `freeze-v5` behaviour). Expect about +11 percentage points on answer type (119 → 135 of 143) and correct answer
language, at ~2–3× the response time (p95 ~16 s).

---

## 10. Example answers (for the demo)

Good (augmented set):
- *"Il numero di materiale della TI-T25-6,3×150 è 2159844 [1]. Fonti: Product Sheet TI-T25-6,3 | EN | V3.01, p. 2. Confidenza IA: Alta"* (IT question, EN source)
- *"Die Materialnummer für BS-6,1×320 ist in den vorliegenden SFS-Dokumenten nicht dokumentiert. Verfügbare Längen für BS-6,1 sind 35 … 300 mm. KI Konfidenz: Mittel"* (false premise detected, no invented number)
- Reverse lookup: *"The product with material number 1713454 is RP48×270n [1, 2]."*

With reasoning (asks back instead of guessing):
- *"La question ne précise pas la longueur de la variante SBT-20 … SBT-20×70 (1805883), SBT-20×100 (1805884), … Veuillez préciser la longueur souhaitée. Confiance IA: Moyenne"*

Failure worth showing honestly: FS-010 (DoP languages) → index gap, see §11.

Demo script idea (2 min): DE question → answer + page citation → click source page; FR question on an EN product
sheet; "price of BS-6,1?" → not documented + pointer; "material number of IR2-4,8?" → asks for the length;
confidence label and response time visible.

## 11. Known limitations

- **Index gaps:** DoP table-of-contents pages (pp. 1–2) are not indexed (FS-010); 70 image-only files are not
  indexed (Apertus vision invented table numbers in a test, so captioning was deferred).
- **Catalogue vs product sheet numbers** differ; the model sometimes quotes the catalogue article number. Needs
  SFS to confirm which is current; then prefer product-sheet rows (or fill numbers from `variants.jsonl` by code).
- **Detail:** answers often name the right variant but omit packing unit / material number (rule 8). Deterministic
  fill from structured variant data is the planned fix.
- **Two-hop questions** (FS-X01 TPO on concrete, FS-X09 TIA combination row) and FS-036 (ask back vs list) remain unstable.
- **Response time:** 70B on a shared gateway: p95 6 s (frozen) / 16 s (reasoning); first call per question, later calls hit the cache.
- Scoring here is an automatic proxy (numbers and codes from the must-have facts, gold page); read the answers too.

## 12. Reproducibility

```bash
git clone https://github.com/NeonBerg/neonberg-basel-sfs.git && cd neonberg-basel-sfs && git checkout feature/pipeline
bash scripts/setup_env.sh && bash scripts/fetch_corpus.sh            # venv, models, corpora (pinned commits)
sbatch -A <ACCOUNT> jobs/embed_cineca.sbatch                          # records + embeddings (~10–20 min GPU)
sbatch -A <ACCOUNT> jobs/serve_cineca.sbatch                          # retrieval server
PYTHONPATH=src .venv/bin/python -m sfs_rag.answer "Bis zu welcher Länge gibt es die BS-6,1?"
PYTHONPATH=src .venv/bin/python -m sfs_rag.batch questions.xlsx       # final set → answers + sources + times
PYTHONPATH=src .venv/bin/python -m sfs_rag.eval_answers --set dev|test|aug-test [--workers 8]
LLM_NAME=apertus-v1-5-70b-thinking ...                                # reasoning on
```

Result files (git-ignored, in `artifacts/`): `eval_answers_v5.*` (dev, frozen), `eval_answers_test.*`,
`eval_answers_aug_test.*` (frozen), `*_thinking.*` (1st reasoning try), `*_reason.*` (reasoning + format),
`eval_multilingual.json`, `eval_retrieval.json`. Gold pages: `eval/dev_gold.json`, `eval/test_gold.json`.

## 13. Path to SFS integration

- Same pipeline behind an internal API; documents re-indexed incrementally (record ids and embedding hashes are
  deterministic, only changed records are re-embedded).
- Vectors + metadata → pgvector / Databricks Vector Search; Apertus via the CSCS gateway or self-hosted (open weights).
- Structured product data (SAP material master) would replace parsed product-range tables and settle the
  catalogue-vs-sheet number question.
- Feedback loop: the answer cache and the per-answer reasoning give an audit trail per question.

## 14. Suggested slide outline (10 slides)

1. **Title + one-liner**: sovereign, cited, multilingual SFS assistant (Apertus).
2. **The problem**: 819 documents, 4 languages, facts in tables, numbers that must be exact; four answer types.
3. **Our approach**: "simple, cited, honest": diagram from §5.
4. **Getting the data right**: tables rebuilt with Docling, whole-page context, dedup, superseded docs, code normalisation.
5. **Multilingual retrieval**: 8B embedder + rewrite + reranker; 0.96 top-5 on held-out, every language ≥ 0.87; no translation layer.
6. **Trust**: deterministic answers, page citations in SFS format, every number checked, rule-based confidence label.
7. **Results**: official test 5/5 answer type; augmented 143: 119 → 135 with reasoning; p50 3 s (frozen).
8. **What reasoning taught us**: thinking model helps decisions, not detail; output format + fallback (the 4,000-token runaway).
9. **Sovereign deployment + SFS integration**: Apertus (CH), open weights, EuroHPC GPU, no vector DB, no cloud; path to SAP / pgvector.
10. **Limitations and next steps**: index gaps, catalogue vs sheet numbers (question for SFS), structured fact fill, images.
