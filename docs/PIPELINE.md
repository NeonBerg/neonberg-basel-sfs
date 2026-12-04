# NeonBerg SFS assistant: retrieval pipeline, setup and findings

Status as of **4 Dec 2026, ~19:30 CET** (Hack Apertus Basel; submission Sat 5 Dec, 14:30).

| Part | Status |
|---|---|
| Dataset downloaded and checked (819 files) | Done |
| Apertus gateway access tested (8B + 70B) | Done |
| Team corpora reviewed (Kushal: `verified-corpus`, Sid: `sfs-corpus`) | Done; Sid's chosen as index base |
| Index records (`build_records`) | Done: 10,012 records, all 13 gold pages present |
| Gold labels for the 20 development questions | Done: `eval/dev_gold.json` |
| GPU embedding (`embed`, Qwen3-Embedding-0.6B) | Code ready, **not yet run** (Alex GPU queue was full; to be run on Cineca) |
| Hybrid retrieval (dense + BM25 + exact lookup) | Code ready; BM25 + exact tested on CPU |
| Retrieval evaluation (`eval_retrieval`) | Code ready, runs in the GPU job |
| Reranker, Apertus answer step, end-to-end evaluation | Next |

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
  build_records.py   Sid's chunks + filtered Kushal OCR -> artifacts/records.jsonl
  embed.py           Qwen3-Embedding on GPU -> artifacts/embeddings.npy (incremental)
  retrieve.py        hybrid retrieval: dense + BM25 + exact lookup, RRF fusion
  eval_retrieval.py  hit@1/3/5/10 + MRR per method on the 20 dev questions
eval/dev_gold.json   gold document + physical page per development question
jobs/embed_cineca.sbatch, jobs/embed_alex.sbatch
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
- **Dense search:** Qwen3-Embedding-0.6B with an SFS-specific query instruction; brute-force cosine similarity on the GPU, since 10k vectors need no vector database.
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
VENV_DIR=$WORK/sfs/venv HF_HOME=$WORK/sfs/hf_cache bash scripts/setup_env.sh
bash scripts/fetch_corpus.sh
# put the API key into .env (created by setup_env.sh)

# --- GPU job: build records, embed, evaluate (~5 min of GPU time) ---
mkdir -p jobs/logs
sbatch -A <YOUR_PROJECT_ACCOUNT> jobs/embed_cineca.sbatch
squeue --me
cat jobs/logs/sfs-embed-<jobid>.out      # retrieval table: hit@k per method + latency
```

Notes:
- `$HOME` on Cineca is small. `setup_env.sh` puts the venv and model cache wherever `VENV_DIR`/`HF_HOME` point and symlinks them into the repo.
- `boost_qos_dbg` (max 30 min) usually starts quickly; remove that line from the sbatch file for the normal queue.
- If `python3` on the login node is older than 3.10, `module load python` first (`module avail python`).
- Quick CPU check without a GPU (BM25 + exact only):
  `PYTHONPATH=src .venv/bin/python -c "from sfs_rag.retrieve import Retriever; R=Retriever(load_dense=False); print([h['citation'] for h in R.search('Artikelnummer 1814780', k=3)])"`

**On NHR@FAU Alex** (where this was developed): `sbatch jobs/embed_alex.sbatch` (a100mig partition). The home quota there is full (109.8 / 104.9 GB), so the venv, models and artifacts live in `$WORK/neonberg` and are symlinked into the repo. On 4 Dec the GPU queue estimate was 2+ hours because of the account's low fair-share, so the job was cancelled.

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
