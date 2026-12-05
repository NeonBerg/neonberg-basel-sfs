# NeonBerg SFS assistant: retrieval pipeline, setup and findings

Status as of **5 Dec 2026, ~09:45 CET** (Hack Apertus Basel; submission Sat 5 Dec, 14:30).
Presentation-ready overview of everything below, with final test results: [`PROJECT_SUMMARY.md`](PROJECT_SUMMARY.md).

| Part | Status |
|---|---|
| Dataset downloaded and checked (819 files) | Done |
| Apertus gateway access tested (8B + 70B) | Done |
| Team corpora reviewed (Kushal: `verified-corpus`, Sid: `sfs-corpus`) | Done; Sid's chosen as index base |
| Index records (`build_records`) | Done: 10,012 records, all 13 gold pages present |
| Gold labels for the 20 development questions | Done: `eval/dev_gold.json` |
| GPU embedding (`embed`, Qwen3-Embedding-8B) | Done on Cineca (10,012 × 4096, 6.5 min on one A100) |
| Hybrid retrieval (dense + BM25 + exact lookup) + Apertus query rewrite (8B) + reranker (on by default since 5 Dec) | Done; see §8, §9 |
| PDF tables rebuilt with Docling (+ pdfplumber fallback), whole-page context, material lists | Done 5 Dec; see §9 |
| Cross-language retrieval eval on Sid's generated set (`eval_multilingual`) | Done 5 Dec; see §9 |
| Retrieval evaluation (`eval_retrieval`, `diag_retrieval`) | Done |
| Apertus answer step (`answer`), retrieval server (`server`), batch runner (`batch`), end-to-end eval (`eval_answers`) | Done, first version; see §8 |
| Freeze (`freeze-v5`) + final runs: official test set (5) and Sid's augmented test set (143), `eval_answers --set test|aug-test` | Done 5 Dec; see §10 |
| Reasoning model (`apertus-v1-5-70b-thinking`) with REASONING/ANSWER format + fallback | Done 5 Dec; see §10 |
| Demo UI, technical report, video, pitch deck | Next |

---

## 1. Git

Repository: **https://github.com/NeonBerg/neonberg-basel-sfs** (public).
Challenge template: https://github.com/HackApertus/basel-sfs

| Branch | Commit | Owner | Content |
|---|---|---|---|
| `main` | `41691de` | organisers' template | Challenge description, README, practice sets (`practice_set/`: training 10, extra training 10, test 5) |
| `feature/data-retrieval` | `3e5ad5a` | Kushal | Shared PDF engine (`src/data_processing/`), `verified-corpus/` (652 docs, 23,876 chunks incl. 840 OCR chunks, 5,521 tables), team workflow doc |
| `feat/sfs-corpus-pipeline` | `faa0048` | Sid | Separate extractor (`src/corpus_*.py`), `sfs-corpus/` (819 docs, 19,192 chunks, 374 product variants, 51 materials, 119 pull-through tests) |
| `feature/pipeline` | this branch | Nitish | Retrieval pipeline (`src/sfs_rag/`), Slurm jobs, setup scripts, gold labels, this document |

```bash
git clone https://github.com/NeonBerg/neonberg-basel-sfs.git
cd neonberg-basel-sfs
git checkout feature/pipeline
bash scripts/fetch_corpus.sh      # extracts Sid's + Kushal's corpora from their branches into data/
```

`fetch_corpus.sh` is pinned to the commits above, so results are reproducible. `LATEST=1 bash scripts/fetch_corpus.sh` takes the newest commit of each branch instead.

Git-ignored local folders: `data/` (corpora), `artifacts/` (records, embeddings, eval output), `.venv`, `.hf_cache`, `jobs/logs/`, `.env` (API key).

---

## 2. Dataset

- **Official download:** https://we.tl/t-kNrVE1Boqb4Vxx0g (zip, 1.05 GB, 819 files; link valid until **10 Dec 2026**).
- **Scripted download:** `bash scripts/download_dataset.sh ../sfs_dataset` resolves the WeTransfer link through its API, downloads, tests and unzips. Run on a login node.
- **Unpacked:** 3.0 GB in `SFS_HackApertus_Basel_2026/`. Read `DISCLAIMER_READ_FIRST.txt` there.
- **Training permission:** SFS confirmed to us that training/fine-tuning on the documents is allowed (the disclaimer text says otherwise).

The pipeline does **not** need the raw dataset: it reads the extracted corpora from the team branches. The raw files are only needed to re-run extraction or OCR.

### Folders (verified file counts)

| Folder | Files | PDF pages | Notes |
|---|---|---|---|
| Product Sheets (6 subfolders: overview, fasteners, sleeves, stress plates, tools, Sika) | 57 | 213 | **Most valuable**: specs, product range tables, material numbers |
| Catalogues (DE / FR / IT) | 3 | 590 | DE 246 pp, FR 136 pp, IT 208 pp: different editions, different page numbers |
| DoPs | 101 | 2,121 | 19 languages per file |
| FR Infos (year folders 2015–2024) | 321 (192 PDF) | 3,712 | Technical bulletins + docx/pptx/xlsx/srt attachments; some superseded |
| Warranties (10/15/20 years) | 227 | 454 | Near-identical files |
| Operating instructions | 4 | 1,052 | Multilingual (isoweld-B alone 562 pp) |
| Hardboard pre-drilling recommendations | 4 | 7 | Gold source for FS-006 |
| ETA | 2 | 39 | ETA 23-0859 v2 (2026) + Z-00924 |
| FM CoC documents | 25 | 25 | Certificates |
| EPDs | 3 | 42 | |
| FR Images | 67 | – | Product photos; file names contain product codes |
| isoweld Pull-through Values | 1 xlsx | – | Header in row 4, values per membrane (PVC/TPO/EPDM) |
| Partial safety factors γM, Roof Calculator FM, contact sheet | 1 each | 18 / 28 / 2 | |

---

## 3. Apertus (CSCS / Keera gateway)

OpenAI-compatible endpoint `https://gateway.keera.ch/api/v1`. Models: `apertus-v1-5-8b`, `apertus-v1-5-8b-thinking`, `apertus-v1-5-70b`, `apertus-v1-5-70b-thinking` (the `-thinking` variants have no tool calls).

```bash
cp .env.example .env      # then put the team API key after APERTUS_API_KEY=
```

Measured from Alex (short German answer, 47 tokens): **8B 0.7 s, 70B 3.7 s.** The 8B answered with the wrong meaning of "Flachdachbefestigung" (solar mounts), so answers must come from retrieved documents only.

On Cineca, compute nodes typically have no internet access, so gateway calls (answer generation) must run from a login node or a node with outbound access. Embedding runs offline on the GPU.

---

## 4. Pipeline layout

```
src/sfs_rag/
  config.py          paths/models from .env (relative paths resolve against the repo root)
  textutil.py        product-code normalisation, product tagging, language detection, citation titles
  build_records.py   Sid's chunks + filtered Kushal OCR + rebuilt tables + material lists -> artifacts/records.jsonl
                     (+ pages.jsonl: full page text, table_text.jsonl: full table text, for the answer context)
  tables.py          PDF tables via Docling (own venv, requirements-docling.txt) -> artifacts/tables.jsonl
  embed.py           Qwen3-Embedding on GPU -> artifacts/embeddings.npy (incremental)
  retrieve.py        hybrid retrieval: dense + BM25 + exact lookup, RRF fusion
  eval_retrieval.py  hit@1/3/5/10 + MRR per method on the 20 dev questions
  eval_multilingual.py  hit@k per question language on Sid's generated set (382) + official translations
eval/dev_gold.json   gold document + physical page per development question
jobs/embed_cineca.sbatch, jobs/embed_alex.sbatch, jobs/tables_cineca.sbatch, jobs/eval_multilingual_cineca.sbatch
scripts/setup_env.sh, scripts/fetch_corpus.sh, scripts/download_dataset.sh
requirements-pipeline.txt
```

### What `build_records` does
1. **Base: Sid's chunks**, skipping:
   - the dataset-terms file and video placeholders ("[No spoken narration…]");
   - chunks under 40 characters (906), except structured rows (product variants, materials, pull-through tests);
   - chunks not in DE/EN/FR/IT (**6,756**, mostly DoP translations and manual sections). Language is detected per chunk with `lingua`, because Sid's corpus has no language on 79% of chunks.
2. **Supplement: Kushal's OCR chunks** (840), matched by file hash + page, dropping 83 junk chunks (>40% non-word tokens or <50 characters) and 12 in other languages. **715 kept**, marked `trust: ocr`.
3. **Exact duplicates collapsed** (2,262). The kept copy prefers normal over OCR, non-superseded, product sheet > catalogue > other. The other locations are kept in `also_in`.
4. **Per record:**
   - **citation in SFS's format**, e.g. `Product Sheet BS-6,1 | EN | V3.01, p. 2`;
   - **normalised product tags** (`bs-6.1`, `tia-t25-6.3`, …) and **material numbers** (7 digits);
   - **`superseded`** for older versions (ETA 23-0859 v1 vs v2).
5. **Result: 10,012 records.**
   - By category: technical updates 4,856, transcripts 1,025, warranties 990, operating instructions 694, catalogues 676, product sheets 671, DoPs 488, others 612.
   - By language: EN 5,626, DE 2,147, IT 981, FR 572, unknown 686.
   - 3,506 records carry product tags; 1,037 carry material numbers.

**Incremental updates:** record ids are deterministic and `embed.py` stores a hash per record, so when improved OCR arrives only new or changed records are re-embedded. To improve OCR later, replace a page's OCR chunks (same file hash + page) and re-run the job.

### Retrieval
- **Dense search:** Qwen3-Embedding-8B (4096-dim) with an SFS-specific query instruction; brute-force cosine similarity on the GPU, since 10k vectors need no vector database. Needs a GPU with >= 24 GB at index and query time (~16 GB weights in bf16).
- **BM25:** a tokenizer that keeps codes whole (`bs-6.1x300`, `tia-t25-6.3`) and also emits their parts, with `,` → `.` and `×` → `x` normalisation.
- **Exact lookup:** by material number in the query, then by product code; product-variant rows and product sheets first.
- **Fusion:** Reciprocal Rank Fusion (weights dense 1.0, BM25 1.0, exact 0.7); OCR records ×0.8, superseded ×0.7.

---

## 5. Run on Cineca (Leonardo Booster)

```bash
# --- on a login node (internet) ---
git clone https://github.com/NeonBerg/neonberg-basel-sfs.git && cd neonberg-basel-sfs
git checkout feature/pipeline
nvidia-smi 2>/dev/null || true     # driver version decides TORCH_INDEX (cu126 default; cu128 needs driver >= 570)
# Python >= 3.12 is required (numpy 2.5 pin); Leonardo only has 3.11, so fetch a standalone 3.12 with uv:
python3.11 -m venv $WORK/$USER/sfs/uvtool && $WORK/$USER/sfs/uvtool/bin/pip install -q uv
UV_PYTHON_INSTALL_DIR=$WORK/$USER/sfs/python $WORK/$USER/sfs/uvtool/bin/uv python install 3.12
PYTHON=$(ls $WORK/$USER/sfs/python/cpython-3.12*/bin/python3.12 | head -1) \
  VENV_DIR=$WORK/$USER/sfs/venv HF_HOME=$WORK/$USER/sfs/hf_cache bash scripts/setup_env.sh
bash scripts/fetch_corpus.sh
# put the API key into .env (created by setup_env.sh)

# --- GPU job: build records, embed, evaluate (~10-20 min of GPU time with the 8B embedder) ---
mkdir -p jobs/logs
sbatch -A <YOUR_PROJECT_ACCOUNT> jobs/embed_cineca.sbatch
squeue --me
cat jobs/logs/sfs-embed-<jobid>.out      # retrieval table: hit@k per method + latency
```

Notes:
- `$HOME` on Cineca is small. `setup_env.sh` puts the venv and model cache wherever `VENV_DIR`/`HF_HOME` point and symlinks them into the repo.
- `boost_qos_dbg` (max 30 min) usually starts quickly; remove that line from the sbatch file for the normal queue.
- `$WORK` is shared by the project, so use `$WORK/$USER/...`. Don't run `setup_env.sh` with `module load python` active unless the script unsets `PYTHONPATH` (it now does): the module's pip on `PYTHONPATH` breaks the venv's pip.
- Model downloads through Hugging Face's Xet backend hung on the login node (no progress for 5 min); `setup_env.sh` sets `HF_HUB_DISABLE_XET=1` (~30 MB/s, ~10 min for the 8B embedder).
- Quick CPU check without a GPU (BM25 + exact only):
  `PYTHONPATH=src .venv/bin/python -c "from sfs_rag.retrieve import Retriever; R=Retriever(load_dense=False); print([h['citation'] for h in R.search('Artikelnummer 1814780', k=3)])"`

**On NHR@FAU Alex** (where this was developed): `sbatch jobs/embed_alex.sbatch` (a100 partition; a MIG slice is too small for the 8B embedder). The home quota there is full (109.8 / 104.9 GB), so the venv, models and artifacts live in `$WORK/neonberg` and are symlinked into the repo. On 4 Dec the GPU queue estimate was 2+ hours because of the account's low fair-share, so the job was cancelled.

---

## 6. Findings from this session

### 6.1 The challenge (SFS deep dive, 4 Dec)
- **Task:** an Apertus-based assistant answering flat-roof fastening questions from the 819 documents. Every answer cites **document + page**, or clearly says "not documented".
- **Scoring:** on Nick's hidden question set, by answer correctness, source-reference accuracy, handling of uncertainty and response time (AI judge, checked by Nick).
- **Jury criteria:** answer quality and traceability, robust document handling, usability, reproducible sovereign deployment, feasibility of SFS integration. Bring a one-page architecture: platforms, tools, hosting.
- **SFS's guidance:** "Simple, cited and honest beats fancy."
- **Development questions cover four answer types:**
  - **Answer:** exact facts such as material numbers and lengths.
  - **Not documented:** prices, price list.
  - **Out of scope:** wind-load calculation, insulation, BS-6,1 on concrete.
  - **Clarifying question:** sleeve and screw not named.

  The expert answers end with a confidence label ("KI Konfidenz: Hoch / Mittel / Niedrig"), which we should copy.
- **Deliverables:**
  - public repo
  - technical report (≤ 6 pages)
  - demo video (≤ 2 min)
  - pitch deck (≤ 10 slides)
- **Timing:** submit Sat 14:30 on sprintd; pitch 15:00–17:00.

### 6.2 Dataset gotchas
- **Best sources:** Product Sheets and DoPs. **Low value:** 227 near-identical warranties and 321 FR Info files (2015–2024, some superseded).
- **Code spellings:** `BS-6,1` (DoPs, catalogue) vs `BS-6.1` (file names); normalise codes.
- **"FR" in file names means Flat Roof**, not French (fixed in our title builder).
- **Page numbers:** the golden citations use the physical PDF page, which equals the printed page (DE catalogue S. 139 / S. 203 = physical 139 / 203; BS-6,1 p. 2 = physical 2). We cite the physical page.
- **Article numbers repeat:** one number appears on many catalogue pages (1814780 on 10 pages, 1756723 on 7). The golden answer cites the product's own range table, so ranking must prefer the defining row or page.
- **Some gold answers combine pages:** e.g. the magnet set description is on DE catalogue p. 121, but its article number is printed elsewhere (p. 233).

### 6.3 Team data plan review (`NeonBerg_Data_Workflow.docx`)
- **Six of 15 inferred folder categories were wrong.** The most serious: the Product Sheets folder was labelled "DoPs". Others: warranties labelled as "DoP short forms", FR Infos as a "mixed library", hardboard recommendations as "installation instructions".
- **Scope:** the plan was too large for the time available. We recommended a text + tables v1, images tomorrow, and a pilot on the gold-source pages.
- Full review: `docs/data_workflow_review.md`.

### 6.4 Kushal's corpus (`feature/data-retrieval`, 3e5ad5a)
- **Schema:** all 23,876 chunks have the 11 agreed keys; chunk ids are unique; pages are physical.
- **Mix:** 80% of chunks are DoPs (all 19 languages) and FR Infos; product sheets are 1.4%.
- **Problems:**
  - `products` is empty on 99.5% of chunks;
  - `doc_title` is page-header text;
  - flattened table text loses merged cells (BS-6,1 packing unit 1000 appears only for 35 mm);
  - `row_role=defining` misses some gold pages;
  - chunks are up to 16k tokens.
- **Garbled text:** about 26 pages carry text with broken font encoding (letters shifted by 3, e.g. `ydsrxu` = "vapour").
- **OCR update:** purely additive (+840 chunks, 0 removed or changed), all `unverified`.
  - Failed pages went from 229 to 103.
  - 771 of the 840 OCR chunks are FR Info pages, mostly ETA-08/0262 annex drawings.
  - The median junk share is 14%; 58 chunks are more than 40% junk (rotated tables); 68% have unknown language.
  - OCR text is new content, not a duplicate of the existing page text (median overlap 0%).

### 6.5 Sid's corpus (`feat/sfs-corpus-pipeline`, faa0048), chosen as the base
- **Complete:** all 620 unique PDFs, 8,252 / 8,258 pages, all xlsx/docx/pptx/srt/txt; duplicates collapsed.
- **Gold facts present:** BS-6,1×300 (p. 2), FI-R-20×70n (cat. p. 139), IF/IG-C-82×40, TIA-T25-6,3×90, magnet set, Durocoat (ETA p. 4).
- **Strengths:**
  - product tags on 45% of chunks;
  - chunks ≤ 1,500 characters (good for embedding);
  - clean titles;
  - **`variants.jsonl`: 374 product variants (52 families) with correct merged-cell inheritance**, verified for all 17 BS-6,1 lengths;
  - `materials.jsonl` and `pull_through_tests.jsonl`.
- **Gaps:**
  - language missing on 79% of chunks;
  - 1,088 chunks under 50 characters and 5,706 exact duplicate texts (both handled in `build_records`);
  - only 215 OCR pages (Kushal's OCR fills this);
  - no variant rows for Tools & Accessories, TPR-6.3, FI-PAD and IF-70x70;
  - both ETA 23-0859 versions present (v1 marked superseded by us).

### 6.6 Retrieval smoke test (CPU, BM25 + exact lookup only, before embeddings)
| Question | Gold | Result |
|---|---|---|
| FS-003 BS-6,1 longest length + material no. | Product Sheet BS-6,1 p. 2 | rank 2 (variant row `BS-6,1×300 … 2156413`) |
| FS-X06 article number 1814780 | DE catalogue p. 139 | **rank 1** |
| FS-006 Knauf Aquapanel pre-drilling | Hardboard Knauf p. 2 | **rank 1** |

The full table (dense vs BM25 vs exact vs hybrid on all 17 questions with gold pages) is produced by the GPU job.

### 6.7 Decisions taken
- **Sid's corpus is the index base; Kushal's OCR is added on top**, filtered and ranked lower. It must never be the only support for a number.
- **No generator fine-tuning:** 20 Q&A pairs are far too few, a fine-tuned model can't be served through the gateway, and the errors are in retrieval and parsing. Optionally **fine-tune the embedding model** on synthetic (question, chunk) pairs generated by Apertus, about 2–3 h end to end, of which ~20 min is training. Exclude the dev gold pages from the training data.
- **Embedder: Qwen3-Embedding-8B instead of 0.6B** (decided 4 Dec, evening). Questions are DE/FR/IT while most product sheets are EN, and the larger model is much stronger cross-lingually; on a full A100 (Leonardo) the cost is minutes of embedding and tens of ms per query. Reranker stays 0.6B for now.
- **Images:** deferred until the text pipeline works. FR Images file names already contain product codes.
- **The 5 test questions are never used for tuning;** run them once at freeze.

---

## 7. Next steps
1. Run `jobs/embed_cineca.sbatch` and read the retrieval table. Fix questions that miss the gold page in the top 5.
2. Add the reranker (Qwen3-Reranker-0.6B, already in `setup_env.sh`) if gold pages sit in the top 10 but not the top 3.
3. Answer step with Apertus 70B (8B as fast fallback). Prompt rules:
   - use retrieved pages only
   - cite in SFS format
   - say "not documented" and point to the web shop or sales
   - refuse out-of-scope questions
   - ask back when products aren't named
   - answer in the user's language
   - end with a confidence label

   Exact facts come from `variants.jsonl`.
4. End-to-end evaluation on the 20 dev questions:
   - must-have / must-not-say checks
   - answer-type accuracy
   - p50/p95 latency
   - 8B vs 70B
5. Freeze, then run the 5 test questions once. Batch runner for Nick's final list: question → answer + sources + timestamps (JSON).
6. Optional: embedding fine-tuning; better OCR (rotation detection, higher DPI, or a GPU vision model for hard pages); images.

---

## 8. Answer pipeline (added 4 Dec, evening)

### 8.1 Flow and where it runs
Cineca GPU nodes have **no internet** (gateway, Hugging Face and PyPI all unreachable; tested), and login nodes
kill processes after 600 s CPU time (`ulimit -t`), so the 8B embedder can't run there. The pipeline is split:

```
login node (internet)                          GPU node (A100, no internet)
  answer.py: language (lingua, DE/EN/FR/IT)      server.py: HTTP retrieval service
    1. rules: price -> "not documented"            8B embedder + BM25 + exact lookup (+ reranker)
              wind load for a building -> out of scope
    2. rewrite.py: Apertus 8B -> EN/DE + terms
    3. POST /search  ─────────────────────────▶  top 24 chunks
    4. group chunks by page -> 8 pages
    5. Apertus 70B (temperature 0, seed 42): answer from numbered sources, [n] citations, TYPE tag
    6. code: map [n] -> SFS citations, check every number against the cited pages,
       confidence label by rule (KI Konfidenz Hoch / Mittel / Niedrig)
```
On one machine with a GPU **and** internet, `Assistant()` uses the retriever directly (no server).

**Determinism:** retrieval is exact (brute-force cosine, no vector DB) with fixed tie-breaks; every LLM call is
temperature 0 with a fixed seed and is cached under a hash of the full request (`artifacts/llm_cache.jsonl`),
so the same question returns the same answer. **Confidence** is computed, not asked from the model: high =
cited, all numbers found on the cited pages, no OCR/superseded source; low = no citation or an unsupported number.

**No vector database:** 10k vectors are a 164 MB NumPy matrix searched in ~30 ms. For SFS integration the same
vectors + metadata can go into Databricks Vector Search / pgvector without changing the retrieval logic.

### 8.2 Run it (Cineca)
```bash
# GPU retrieval server (normal queue up to 4 h; or --qos=boost_qos_dbg -t 00:30:00 for a quick test)
sbatch -A AIBST_AGROROBT jobs/serve_cineca.sbatch     # ready after ~2 min: artifacts/retrieval_server.json
# on the login node
export PYTHONPATH=src
.venv/bin/python -m sfs_rag.answer "Bis zu welcher Länge gibt es die BS-6,1?"
.venv/bin/python -m sfs_rag.batch questions.xlsx      # final set: -> artifacts/answers/*.jsonl + .xlsx
.venv/bin/python -m sfs_rag.eval_answers              # 20 dev questions, end to end
scancel <jobid>                                       # stop the server when done
```
Settings: `LLM_NAME` / `LLM_BASE_URL` / `LLM_API_KEY` (README names) or `APERTUS_*` in `.env`. Before running
`eval_retrieval` in a GPU job, precompute rewrites on the login node: `python -m sfs_rag.rewrite`.

### 8.3 Retrieval results (17 dev questions with gold pages, eval job 66223259)
| setup | hit@1 | hit@3 | hit@5 | hit@10 | MRR | facts@5 | retrieval time |
|---|---|---|---|---|---|---|---|
| hybrid | 5 | 6 | 6 | 8 | 0.333 | 12/16 | 30 ms |
| + 8B rewrite (**used**) | 4 | 7 | 8 | 9 | 0.315 | 11/16 | 89 ms (+0.6 s rewrite) |
| + 70B rewrite | 4 | 8 | 8 | 9 | 0.350 | 12/16 | 117 ms (+~15 s rewrite) |
| + reranker 0.6B | 3 | 7 | 8 | 10 | 0.304 | 12/16 | ~1 s |

- Extraction is not the bottleneck: the key facts are on the extracted gold page for all 16 checkable questions
  (`diag_retrieval`). facts@5 (a top-5 page contains the key facts, gold page or not) is ~12/16 everywhere.
- The 0.6B reranker improves hit@10 but lowers hit@1: off by default (`--rerank` flag). A 4B reranker is untested.
- Never retrieved: table pages (System and Product Overview p. 1, FI-R-20n combination table). Idea: index an
  Apertus-written text description of table-heavy pages as extra records citing the same page.

### 8.4 End-to-end results (20 dev questions, prompt ans-v2)
- **Answer type 18/20 correct** (v1: 16/20). The two misses were TYPE-tag parsing (FS-036 asked back correctly
  but the tag was inline, now fixed) and FS-032 (correctly says "not documented" but untagged).
- Gold page cited: 7/17. Often an equivalent page is cited instead (DE catalogue instead of product sheet).
- Response time p50 5.4 s, p95 25 s, almost all of it the 70B call (gateway was slow tonight).
- Known problems to fix next:
  - FS-X09 (TIA + sleeve length for 250 mm on concrete): wrong. The TIA product sheet combination table isn't
    retrieved; the model mixes up fastener and sleeve. Confidence still "high", so the confidence rule needs a
    stronger check (e.g. key product of the question present in the cited rows).
  - FS-036 answered in English to a German question: enforce the answer language (check + one retry).
  - FS-032 cites unrelated pages with "high" confidence on a "not documented" reply.
  - Material numbers are sometimes left out (FS-X05 1756723) even when on a retrieved page.
- Full answers: `artifacts/eval_answers.log` (v1: `eval_answers_v1.log`).


## 9. Tables, page context and cross-language check (5 Dec)

### 9.1 Multilingual retrieval: no translation layer needed
Qwen3-Embedding-8B maps DE/EN/FR/IT into one space; questions are additionally rewritten to EN + DE by Apertus
8B (`rewrite.py`). Measured on Sid's generated set (`feat/sfs-corpus-pipeline`, 382 answerable questions, gold =
evidence chunk): top-5 hit with rewrite + reranker is DE 0.95 / EN 0.93 / FR 0.91 / IT 0.91 (round 3 below).
The embedder alone scores the same in every language; the language gap sits in BM25 (keywords) and the reranker
closes it. Translating the corpus to English would add translation errors in codes/tables and still need the
originals for citations. Sid's generated questions and translations were checked: numbers and codes match their
evidence, no train/test overlap, and the generator reproduces the committed files byte for byte.

### 9.2 What was wrong (20 dev questions) and what changed
| Cause | Example | Change |
|---|---|---|
| PDF text extraction flattens tables | FS-006 Knauf "Yes" for 12,5 mm read as "recommended"; TIA combination table as a number stream | `tables.py`: Docling (TableFormer, cell text from the PDF text layer, no OCR/generation). Very large grids (System Overview 34x26) hit Docling's decode limit: pdfplumber fallback with extra side borders. 947 tables -> row records ("header: value; ..."), whole-table records, and for bullet matrices per-column / per-group lists |
| Model sees only the retrieved chunk of a page | FS-009 had the rpm but not "min. 500 W / 18 V / 2,5 Ah" | `pages.jsonl`: whole page (≤ 4,000 chars) or the retrieved chunks with their neighbours; a hit on a table row shows the whole table (row lines, ≤ 6,000 chars) |
| "Which products are made of X" needs ~10 sheets | Sid's material_group 0/16 | `material_list` records per material/grade from `materials.jsonl`, names in DE/EN/FR/IT |
| Catalogue tables crowd out product sheets | the same table in the DE/FR/IT catalogues; 30 product sheets repeat "Products to combine with" rows | drop catalogue rows already covered by product-sheet rows (429), keep one copy per numbers+codes signature (1,247 dropped), one combine row per product code (263 dropped); retrieval keeps at most 2 rows per table in front; answer step groups 60 candidates instead of 24 |
| Outdated documents win | FS-032 quoted the 2017 ETA draft (BS-6,1 on concrete) | `FR Infos/2017/2017_001_Flat Roof Catalogue…` and `…2017_004_Basic documents for ETA 2017` marked superseded: ranked lower, labelled "OLDER DOCUMENT" in the context, prompt rule: current sources win |
| Answers drop details / wrong type | FS-003 packing unit, FS-X10 article number, FS-036 not asking back | prompt ans-v4: material number + packing unit for every named variant, matching table row only, clarify tag, related facts count as an answer |

Reranker now on by default (`--no-rerank` to skip). Scoring (`eval_answers`) also reports `equiv`: a cited page
that is not the gold page but holds all the key facts.

### 9.3 Results by round
Sid's generated set (382), top-5 hit with rewrite + reranker:

| | v1 (4 Dec index) | round 1 (tables etc.) | round 2 (dedup, drafts) | round 3 (diversity, row lines) |
|---|---|---|---|---|
| all | 0.92 | 0.89 | 0.91 | **0.93** (top-10 0.98) |
| material lists | 0/16 | 10/16 | 11/16 | **11/16** |
| material of X | 46/50 | 34/50 | 37/50 | 40/50 |
| length range | 18/24 | 13/24 | 13/24 | **18/24** |

20 dev questions, end to end (reranker on):

| | before (ans-v2) | round 1 | round 2 | round 3 |
|---|---|---|---|---|
| answer type correct | 19/20 | 17/20 | 18/20 | 17/20 |
| key facts in the answer | 0.52 | 0.63 | 0.57 | 0.62 |
| gold page cited | 6/17 | 8/17 | 7/17 | 7/17 |

Fixed for good: FS-006 (now "required"), FS-009 (5/5), FS-032 (no longer quotes the 2017 draft), FS-X07
(8 -> 10/14). The 20-question numbers move by 1-2 questions per round and are mostly noise from changed contexts;
Sid's 382 questions are the steadier signal. Raw results: `artifacts/eval_answers_v3/v4/v5.*`,
`artifacts/backup_v1|v3|v4/`.

### 9.4 Open
- FS-X01 (TPO on concrete) needs two hops (FI-P-16,0 is the TPO plate; FI-R-20n p. 3 lists the concrete
  fasteners); answered right only when the 2017 catalogue chapter was used. FS-X09 now gets the TIA table but
  picks the wrong row. FS-036 flips between asking back and listing combinations.
- The 2025 catalogue's article numbers differ from the V3.01 product sheets' material numbers for the same
  variant (e.g. IR2-S-4,8x180: 1258202 in the catalogue): worth asking SFS which one is current.
- Not yet run on Sid's held-out 143-question test split as a final check.
- 70 image-only files are not indexed (captioning deferred; Apertus vision invented table numbers in a test).

---

## 10. Final test runs and reasoning (5 Dec)

Full tables and discussion: [`PROJECT_SUMMARY.md`](PROJECT_SUMMARY.md) §9.3–9.4.

- Frozen version (tag `freeze-v5`): official test 5/5 answer type (FS-010 wrong: DoP pp. 1–2 not indexed);
  augmented test 119/143 answer type, gold page 74/98, p50 3.0 s. Clarifying questions 0/10, material numbers
  21/31 (catalogue vs product-sheet numbers), 16–18 answers in the wrong language.
- `apertus-v1-5-70b-thinking` reasons only when told to, and with our long prompt writes the reasoning as plain
  text. With the REASONING/ANSWER output format (`answer.REASONING_FORMAT`, `split_reasoning`): 135/143 answer
  type, 3 wrong-language answers, p50 8.7 s / p95 16.2 s (8 parallel). Facts unchanged (0.57).
- Fallback: a reply > 8,000 characters (runaway reasoning hitting the 4,000-token limit), without an answer, or
  with reasoning in the answer is answered again by the non-thinking 70B with the frozen prompt (4 of 147 replies).
- **Default since 5 Dec, ~10:00:** `apertus-v1-5-70b-thinking` (`APERTUS_MODEL` in `.env`; `llm.MODEL_PLAIN` = the
  same model without reasoning, used for 70B query rewrites and the fallback). Frozen behaviour: `APERTUS_MODEL=apertus-v1-5-70b`. Eval: `eval_answers --set
  dev|test|aug-test --workers N` (`--workers 1` to measure response time).


---

## 10. Demo app (5 Dec)

`src/sfs_rag/app.py`: FastAPI on the login node (`127.0.0.1:8800`) with `POST /api/ask`, `GET /api/health`,
`GET /api/examples`, docs at `/api/docs`. It serves `ui/dist/` (React build, committed because the cluster has no
Node.js) or, until that exists, `src/sfs_rag/ui_basic.html`. Questions and answers are logged to
`artifacts/ui_log.jsonl`. The UI contract for the frontend is in `docs/UI_HANDOFF.md`; `ui/mock/ask.json` holds 8
real responses (DE/EN/FR/IT; answer, not_documented, out_of_scope, clarify).

```bash
sbatch jobs/serve_cineca.sbatch                                   # GPU retrieval server
unset PYTHONPATH; PYTHONPATH=src .venv/bin/python -m sfs_rag.app  # login node
ssh -N -L 8800:localhost:8800 <user>@login05-ext.leonardo.cineca.it   # laptop -> http://localhost:8800
```

Language detection labels short French questions with English loanwords as EN ("Qu'est-ce que le set d'aimants
isoweld ?"); the answer text still came out in French, but the labels (Sources/confidence) follow the detected
language.

Response times: language detection (lingua) used a Rust thread pool sized to all 128 cores of the shared login
node and took 0.3-6.5 s per question, untimed between the stages. `config.py` sets `RAYON_NUM_THREADS=1`: same
languages, ~1 ms. The stage timings (`rewrite`, `retrieve`, `generate`, `fallback`) now add up to `total`.
