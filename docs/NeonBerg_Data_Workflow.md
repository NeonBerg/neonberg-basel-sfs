# NeonBerg: SFS data-processing workflow (team handover)

**Hack Apertus Basel · 4 December 2026 · v1.1**

This is the team reference. It states who does what, in which order, and against which contract. The detailed technical references are:
- **[Part 1: records, Nitish's chunk keys, IDs, chunking, verification, OCR](../src/data_processing/kb_output_schema.md)**
- **[Part 2: 13 category profiles](../src/data_processing/kb_category_profiles.md)**

Where this document and the references differ, the references win.
All examples are fictitious. Folder labels D01–D15 are pseudonyms; the real paths are in the private local `category_report.md`.

## 1. Mission, status and decisions

**Mission:** a source-grounded technical knowledge base for Nitish's Apertus pipeline. It consists of complete, traceable Markdown and JSON/JSONL plus separate image assets. Accuracy takes precedence over coverage of speculative facts. The knowledge-base format is not the answer format.

**Presentation requirements** (Nitish's notes, pp. 1–2):
- **Questions to support:** product retrieval, fastener/sleeve compatibility, intended use, dimensions, certifications.
- **Sources:** the latest applicable sources, with one or more document/page references per answer.
- **Inputs and outputs:** text/image input with a text baseline and OCR capability; answers in the user's language; short yes/no/unknown answers where appropriate; batch JSON/text output for unseen questions.
- **Quality and speed:** avoid false positives; response timestamps; about 2 s mentioned; offline operation.
- **To confirm with the mentor:** latency measurement, batch schema, allowed deployment. A hosted Apertus endpoint is not offline. Never present engineering or safety decisions as warranted by these documents.

**Status (4 Dec):**
- Done: inventory and PDF/non-PDF investigation (passes 1–3). Pass 4 was not run.
- Contract v1.1 is reconciled with Nitish's interface.
- No extraction, embedding or end-to-end evaluation has been done yet.

**Team decisions:**

| Topic | Decision |
|---|---|
| Chunks | 512–768 tokens (configurable), ~80-token overlap within a page, never across a physical page. Table rows, headers, units and conditions stay together. |
| Renders | Selected complex pages only |
| OCR | Local OCR approved for scanned or garbled pages. Proposal: Tesseract 5 + pytesseract (Part 1 §8); confirm before install. |
| Languages | Keep all languages; retrieval prioritises DE/EN/FR/IT |
| Manual review | At least 25 records per workstream |
| Summaries | Optional and separate from evidence |
| Versions | Versions, dates and explicit supersession are preserved |

## 2. Dataset findings (passes 1–3, aggregate)

| Format | Original files | Unique (SHA-256) | Notes |
|---|---:|---:|---|
| PDF | 621 | 620 | 8,258 unique pages, ~13.6 M characters, 32,424 embedded image objects (mostly repeated logos and icons) |
| JPG | 144 | 77 | All 58 unique D06 images also exist in D07. 0 GPS EXIF. 32 images ≥ 40 MP. |
| TXT | 15 | 7 | Includes the disclaimer (excluded). 9 identical placeholder copies. |
| SRT | 13 | 5 | 9 identical placeholder copies. ~4–5 real transcripts, about 6.5 h. Every SRT pairs with a TXT of the same name. |
| XLSX | 10 | 10 | 15 sheets. Header below row 1 in 4 sheets; merged cells in 6; formulas in 3; identifier-like columns in 9. |
| DOCX | 10 | 10 | None use heading styles. 11 tables, 15 inline images. |
| PPTX | 6 | 6 | 42 slides, 5 tables, 30 pictures, no speaker notes |
| **Total** | **819** | **735** | 734 unique content files excluding the disclaimer |

- **Pass 1:**
  - Size and structure: 15 top-level folders, 160 directories, 1,338,473,742 bytes.
  - Duplicates: 61 groups, 84 redundant copies (~19.8% of bytes).
  - Integrity: 0 empty files, 0 unreadable files, 0 extension/format mismatches. This does not prove the files are semantically intact.
- **Pass 2:**
  - **Page classes:** 7,904 text; 215 without a text layer; 81 image-backed with a text layer; 14 garbled; 44 blank, near-blank or graphics.
  - **Document types:** 609 born-digital, 6 mixed, 5 scanned. 0 encrypted.
  - **Page numbers:** PDF page labels exist in only 24 PDFs; the printed-number heuristic is noisy.
  - **Tables:** ruled tables on 2,925 of 4,384 sampled pages.
  - **Language:** document level mostly EN, then DE; pages in about 35 languages, from multilingual DoPs.
  - **Speed:** 279 s with 3 workers after the worker-recycling hang was fixed with checkpointing. That is investigation speed, not extraction speed.
  - **Page totals reconciled:** category page totals sum to 8,303 because **one 45-page PDF exists twice inside D07**. 8,303 − 45 = 8,258 unique pages.
- **Pass 3:**
  - 108 of 144 image file names contain an identifier-like token also found in PDF text. These are **candidate** links only.
  - Visual near-duplicate hashing is unreliable here, so only exact hashes are used.

## 3. Categories and ownership

| Folder | Inferred category | Files / PDF pages | Owner |
|---|---|---|---|
| D01 | Catalogues (DE/FR/IT) | 3 / 590 | Kushal |
| D02 | Multilingual DoPs (1 page without text per document) | 101 / 2,121 | Sid |
| D03 | Environment / compliance | 3 / 42 | Kushal |
| D04 | European Technical Assessments | 2 / 39 | Kushal |
| D05 | Certificates / approvals | 25 / 25 | Kushal |
| D06 | Product photographs (all in D07 too) | 67 / — | Sid |
| D07 | Mixed library: 192 PDFs + 129 other files | 321 / 3,712 | Kushal: PDFs; Sid: all others |
| D08 | Installation instructions | 4 / 7 | Kushal |
| D09 | Training sheet | 1 / 2 | Kushal |
| D10 | Technical manuals (~250 pages each) | 4 / 1,052 | Kushal |
| D11 | Technical data sheet | 1 / 18 | Kushal |
| D12 | 53 DoPs + 4 other PDFs | 57 / 213 | Sid (the others use the generic profile) |
| D13 | Design / calculation guide (12 pages without text) | 1 / 28 | Kushal |
| D14 | DoPs, 2-page forms (179 EN, 48 DE) | 227 / 454 | Sid |
| D15 | Spreadsheet | 1 / — | Sid |

- **Kushal:** 236 PDFs, about 5,470 unique pages.
- **Sid:**
  - D02, D12 and D14: 385 PDFs, 2,788 pages.
  - All 197 non-PDF content files.
  - All image extraction and linking, including useful embedded images from Kushal's PDFs. The engine supplies their page and bbox references.
- The split is by complexity, not by equal counts.
- **Ownership is by SHA-256:** every unique file is extracted exactly once and all of its paths are kept. No second PDF engine is built.

## 4. Category profiles (summary; full definitions in Part 2)

| Profile | Key structured features (when present) | Critical rule |
|---|---|---|
| CAT | family → variants, article no., dimensions, material, coating, pack, application, tools | value + identifier in the same row + header in the same column; DE/FR/IT values compared as conflict candidates |
| DOP | DoP no., product type, intended use, AVCP, hEN/EAD + ETA, notified body, performance rows | characteristic, performance and spec in one row; NPD is never a number |
| ENV | declaration no., declared unit, modules, indicators + units, substances / CAS | every indicator carries its declared unit and module |
| ETA | ETA no., body, scope, resistances per size, installation parameters | transposed tables: the size is the column header; conditions attached |
| CERT | type, number, issuer, holder, scope, standards, dates; warranty terms and exclusions | dates ≠ validity status; no withdrawal or supersession inferred from dates |
| TDS | product, application, dimensions, performance; bulletins: number, affected products, change, supersedes | supersession only from an explicit statement |
| INST | procedures, steps (numbering as printed), parameters, warnings with signal words, tools | a parameter belongs only to its own step block |
| CALC | formulas as printed, variables, assumptions, load tables | keep every formula; undefined symbols → unverified; never computed |
| SDS | identifier, H/P statements, composition (CAS) | pattern and checksum checks |
| TRAIN | text per slide/page/window, product mentions | no facts from transcripts in v1 |
| SHEET | sheet, header rows, identifier column, properties + units, row records | formula and cached value stored separately |
| IMG | hash, paths, size, file-name tokens, embedded page/bbox/caption | explicit association, or two independent signals |
| GEN | Tier 0 only | — |

**Delivery tiers:**

| Tier | Content |
|---|---|
| 0 | Pages, chunks with all 11 Nitish keys, tables, Markdown, image references, issues: for **all** categories, first |
| 1 | Document metadata |
| 2 | Table and product facts |
| 3 | Procedures, warnings, formulas, image relations |

Later tiers never block Tier 0.

## 5. Responsibilities

**Kushal (PDF engine + PDF categories + verification framework):**
- `common/`, `schema/`, `pdf_engine/`, `verify/`, `cli.py`
- profiles CAT, ENV, ETA, CERT, TDS, INST, CALC, SDS, TRAIN-PDF, GEN
- shard `pdf_core`
- the synthetic fixtures
- review of at least 25 of Sid's records

**Sid (template PDFs + non-PDF + images):**
- `profiles/dop.py` (D02, D12, D14 through `PdfEngine`)
- `nonpdf/` (XLSX, DOCX, PPTX, TXT/SRT, standalone JPG)
- embedded-image extraction and all image–product relations
- shards `pdf_template` and `nonpdf`
- review of at least 25 of Kushal's records

**Nitish (consumer):**
- Qwen embeddings, vector store, hybrid retrieval, Apertus, the app, batch runner and timing.
- Reads **only** `$SFS_KB_DIR/merged/`.

## 6. What Nitish receives (input requirements)

- **Data:** `merged/chunks.jsonl` (or `chunks.json` as an array). Every record has the exact keys `doc_id, doc_title, doc_type, language, version, date, file_path, page, section, products, text`, plus extensions such as `chunk_id`, `embed_text`, `locator`, `printed_page`, `pdf_page_label`, `provenance`, `verification_status` and `warnings` (Part 1 §3).
- **Unknown values:** `null` or `[]`, never invented.
- **Page fields:** `page` is the physical PDF page; non-PDF sources set it to `null` and use `locator` instead.
- **Status handling:**
  - `failed` content never appears in chunks.
  - `unverified` must be labelled in answers and must not support confident numeric claims.
  - `generated` content is optional and never evidence.
- **Exact lookups:** `products.jsonl` and `facts.jsonl` support identifier search, comparisons and "same material" (`verified` facts only). `relations.jsonl` provides verified image links and explicit supersession.
- **Citation:** `"{doc_title}, p. {page}"`, adding `" (printed p. {printed_page})"` only when `printed_page_status == "verified"`. Slides cite `slide n`, sheets cite `sheet, cells`, transcripts cite `mm:ss`.
- **Nitish to confirm:**
  - the `doc_type` additions `calculation_guide` and `sds`
  - uppercase language codes and `UNKNOWN`
  - the embedding tokenizer used for chunk sizing
  - whether he embeds `embed_text` or `text`

## 7. Contract, interface and verification (summaries)

- **Files per shard:** `manifest`, `pages`, `chunks`, `tables`, `facts`, `images`, `relations`, `procedures`, `warnings`, `formulas`, `issues` (all JSONL) + `markdown/<doc_id>.md` + `assets/` + `run.json`. The merge adds `products`, `chunks.json` and `qa_summary.json` (Part 1 §1–5).
- **PDF engine:**
  - `PdfEngine.extract(path, file_paths, category) → DocResult` with exactly one `PageResult` per physical page (text, blocks with bbox and font size, tables with cells, image references, issues).
  - Profiles plug in as `ProfileRules.tier1/2/3`.
  - `build_chunks` emits Nitish's record.
  - OCR and rendering run only for failing or selected pages (Part 1 §6, §8).
- **Automatic gates** (`kb verify`; merge refuses errors). Part 1 §7.1 has the full list. They cover:
  - schema, including the 11 keys
  - source hash and locator
  - page/unit coverage
  - failure and garbled-text detection
  - identifiers, numbers and units
  - row/column binding against an **independent** source, not the same parser
  - conditions and footnotes
  - dates and versions
  - duplicates
  - Markdown ↔ JSON consistency
  - image rules
  - status gating
  - synthetic regression fixtures
- **Conflicts:** a candidate is checked against revision, units and applicability before it is confirmed (Part 1 §7.4).
- **Manual review:** at least 25 stratified records per workstream plus all gold-source pages, checked against the rendered original. Zero tolerance for wrong value↔product bindings (Part 1 §7.5).
- **Evaluation:** only the 10 training + 10 extra-training questions. The 5 test questions stay held out until freeze, and the hidden set is never used for tuning (Part 1 §7.6).

## 8. Implementation order and milestones

| Milestone | Owner | Content | Gate |
|---|---|---|---|
| **M0** (≈1–1.5 h) | Kushal | `common/` (IDs, normalise, writer, chunking), JSON Schemas, `kb verify` (schema, refs, 11 keys), synthetic fixture shard; commit + push after approval | G0: Nitish ingests the fixture; Sid builds against it |
| **M1** (+≈2 h) | Kushal | `PdfEngine` Tier 0 + pilot shard D04, D08, D09 (48 pages) | G1: Nitish ingests the pilot privately; Sid starts D14 |
| M1 in parallel | Sid | Non-PDF Tier 0 (XLSX, DOCX, PPTX, transcripts, JPG dedup/derivatives) | — |
| **M2** | Kushal: all PDF categories Tier 0 (tables, failed-page issues). Sid: D14 → D12 → D02 Tier 0 | Complete page-level KB | G2: first full `merge` → Nitish indexes everything |
| **M3** | both | Tier 1 metadata (DOP, ETA, CERT, ENV, SDS) + OCR fallback once installed | — |
| **M4** | both | Tier 2 facts + products; image relations; cross-review (≥ 25 each); `kb eval-dev` | G3/G4 |
| **M5** | Nitish (+ all) | End-to-end retrieval, citations, abstention, language, batch export, latency; freeze before the held-out set | G5 |

Tier 3 (procedures, formulas) only if time allows. Without it, the content stays as complete Tier 0 text.

## 9. Known limitations and fallbacks

| Limitation | Fallback |
|---|---|
| Document types come from keyword rules (~50 files unclassified) | GEN profile + private override list |
| Table detection uses ruling lines only; borderless tables are missed | Tier 0 text keeps the content; `TABLE_BORDERLESS_SUSPECTED` → text-alignment rules or render review |
| Multi-column signal also fires on forms | Engine block order + profile checks; render review on failures |
| 215 pages without text (101 = one per D02 DoP) + 14 garbled | `failed` page records + issue → local OCR (pending install); inspect one D02 page first |
| Formulas, sub/superscripts flattened | raw text kept, `unverified`, render or vision fallback |
| Printed page numbers noisy; labels in only 24 PDFs | Cite the physical page; printed page only after a verified spot-check |
| Language detection unreliable on short or technical text | per-page language + `UNKNOWN` |
| Visual hashes unreliable | exact SHA-256 only |
| Extractor agreement not benchmarked (pass 4 skipped); the 8–10 min estimate is unvalidated | measure in M1/M2 and log in `run.json` |
| Certificate validity cannot be confirmed from documents | answer states this explicitly |

## 10. Exact start instructions for Sid

1. **Get the code** (after Kushal pushes `feature/data-retrieval`):
   ```
   git fetch origin
   git switch -c feature/sid-extraction origin/feature/data-retrieval
   ```
2. **Set up the environment** (Windows / PowerShell):
   ```
   conda create -n neonberg-sfs python=3.12 -y; conda activate neonberg-sfs
   pip install -r src/data_processing/investigation/requirements.txt
   $env:SFS_DATASET_DIR = "<your extracted dataset root, outside the repo>"
   $env:SFS_PRIVATE_OUT = "<private folder outside the repo>\investigation"
   $env:SFS_KB_DIR      = "<private folder outside the repo>\kb"
   ```
3. **Reproduce the allocation locally** (about 5 s; read-only). This needs no files from Kushal:
   ```
   python -I src/data_processing/investigation/pass1_inventory.py
   ```
   - `private/inventory.csv` and `private/dir_map.csv` give the same D01–D15 labels and SHA-256 values for an identical dataset copy. For document types, also run `pass2_pdf.py`, `pass3_other.py` and `build_category_report.py` (about 5 minutes).
   - **Your files:** `top_dir_label` in {D02, D12, D14}, plus every non-PDF file except `DISCLAIMER_READ_FIRST.txt`. Deduplicate by `sha256`.
4. **Start now (no dependency): non-PDF Tier 0** in `src/data_processing/nonpdf/`.
   - Every chunk carries the 11 Nitish keys, with `page: null` and a `locator` (Part 1 §3).
   - **XLSX:**
     - header detection (not always row 1)
     - merged cells kept as spans
     - formula and cached value stored separately
     - `row_group` chunks (header + about 20 rows)
   - **DOCX:** body order, headings from bold/size (no heading styles exist), tables, inline images.
   - **PPTX:** one unit per slide, tables, pictures.
   - **TXT/SRT:** one document per same-stem pair, timing from the SRT, 60–90 s windows. The 9 identical placeholder files of each type → `status: blank`, no chunks.
   - **JPG:** exact dedup by SHA-256 with all paths, 1600 px derivatives, `images.jsonl`. No product links yet.
   - Until M0 lands, produce plain dicts in the contract shape; then switch to `common.ids` and `common.io.write_shard` and run `kb verify`.
5. **At M1** (engine released):
   - Run `PdfEngine` on D14 (simplest: 2-page forms, all text), then D12, then D02.
   - Implement `profiles/dop.py` (Part 2 B.2): DoP number, product type, intended use, AVCP, hEN/EAD/ETA, notified body, the performance table, NPD handling.
   - Tag the language of every page.
   - Render one D02 page that has no text and decide its fallback.
6. **Images (M3–M4):**
   - Useful embedded images from both PDF shards: ≥ 150×150 px, ≥ 0.05 MP, not on more than 30% of a document's pages, deduplicated by pixel hash.
   - Relations by R-IMG-0/1 only (Part 2 B.12).
7. **Rules:**
   - Write only to `$SFS_KB_DIR/shards/pdf_template` and `shards/nonpdf`.
   - Never commit data, outputs, images or review sheets.
   - Hand shards to Nitish only by a private local transfer.
   - Change `common/`, `schema/`, `pdf_engine/` and `verify/` only by agreement with Kushal.
   - Commit code to your own branch; a PR into `feature/data-retrieval` follows after review.
8. **Definition of done per delivery:**
   - `kb verify` passes with no errors
   - `run.json` records counts and timings
   - every failed page or unit has an issue with a fallback
   - at least 25 of Kushal's records reviewed, with the results in a private CSV

## 11. Security and Git

- **What stays local:** the dataset and all derived outputs stay outside the repo. Processing is local only, with no content sent to hosted AI.
- **What gets published:** only code, synthetic fixtures, this aggregate workflow and the official download link.
- **Commit hygiene:** review the staged diff before every commit; no blanket `git add`. A local pre-commit hook blocks data-like files, large files and private paths.
- **Model rules:** use the official Basel model requirements and confirm that Qwen is eligible. Local Claude Code is not local inference.
- **After the event:** delete dataset copies unless SFS grants written permission.

## 12. Open items (do not block the pilot)

- OCR install approval (proposal in Part 1 §8).
- Nitish's confirmation of the `doc_type`/language enums and the tokenizer.
- Push approval for `feature/data-retrieval`, so Sid and Nitish can pull the contract and code.
- Qwen model eligibility, offline deployment, and how the 2-second target is measured.

**References:**
- official repository https://github.com/HackApertus/basel-sfs
- team repository https://github.com/NeonBerg/neonberg-basel-sfs
- presentation notes, pp. 1–2
- SFS terms of use
- investigation scripts in `src/data_processing/investigation/`
- the private `category_report.md` (local only)
