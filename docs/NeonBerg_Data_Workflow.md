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
| Versions | Versions, dates and explicit supersession are preserved. Versions come only from an explicit label in the document or an explicit file-name pattern (e.g. `_V3.01`), with `version_source` recorded. |
| Citations | **Physical PDF page, starting at 1.** Printed page offsets are not verified (the field stays informational). |
| OCR | Corpus-wide OCR postponed. Incomplete **gold-source** pages are flagged for targeted local OCR or manual recovery, never treated as complete. |
| Pilot | Gold-source documents of the permitted development questions; the 48-page D04/D08/D09 pilot is kept as a regression test. |
| Commits | No automatic AI co-author trailers; AI-use disclosure is handled separately. |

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

## 3. Categories and ownership (corrected 4 Dec after Nitish's review against the data and the 20 development questions)

| Folder | Category (corrected) | Files / PDF pages | `doc_type` default | Owner · priority |
|---|---|---|---|---|
| D12 | product-sheet PDFs (zero DoPs) | 57 / 213 | `product_sheet` | **Kushal 1** |
| D01 | catalogue PDFs: German first, then French / Italian | 3 / 590 | `catalogue` | **Kushal 2 (DE), 4 (FR/IT)** |
| D08 | pre-drilling guidance for hardboard | 4 / 7 | `manual` | **Kushal 3** |
| D15 | one spreadsheet workbook | 1 / — | `excel` | **Sid 1** |
| D02 | DoP documents (English sections first) | 101 / 2,121 | `dop` | **Sid 2** |
| D07 | bulletin PDFs + attachments (192 PDFs + 129 other files) | 321 / 3,712 | `fr_info` | **Sid 3** (bulletins + relevant non-PDF) |
| D04 | ETA documents | 2 / 39 | `eta` | **Sid 4** |
| D14 | warranty documents (not DoPs) | 227 / 454 | `warranty` | **Sid 5** (templates + metadata) |
| D09 | contact list (international) | 1 / 2 | `other` | **Sid 6** |
| D11 | safety-factor tables | 1 / 18 | `calculation_guide` | postponed |
| D03 | environment/compliance documents | 3 / 42 | `environmental` | postponed |
| D05 | certificate/approval documents | 25 / 25 | `certificate` | postponed |
| D10 | long technical manuals | 4 / 1,052 | `manual` | postponed |
| D13 | design/calculation guide | 1 / 28 | `calculation_guide` | postponed |
| D06 | photographs (all in D07 too) | 67 / — | `image` | postponed (images) |

- **Category defaults:** the engine applies this mapping before any keyword rule (`doc_type_rule: category_default`; code: `src/data_processing/common/categories.py`, labels only).
- **Image extraction and lower-priority categories are postponed** until text-to-text retrieval works.
- **Ownership is by SHA-256:** every unique file is extracted exactly once and all of its paths are kept. One shared PDF engine; no second engine.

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

**Kushal (shared PDF engine + product-sheet and catalogue PDFs + verification framework):**
- `common/`, `pdf_engine/`, `verify/`, `cli.py`, synthetic tests
- D12 → D01 German catalogue → D08 → D01 French/Italian; technical table extraction
- shard `pdf_core`
- review of at least 25 of Sid's records

**Sid (DoPs, bulletins, ETAs, warranties, spreadsheet, non-PDF):**
- D15 spreadsheet → D02 DoPs (English sections first) → D07 bulletins + relevant non-PDF → D04 ETAs → D14 warranty templates/metadata → D09 contacts
- `profiles/dop.py`, bulletin and warranty metadata rules, `nonpdf/`
- shards `pdf_template` (D02, D04, D07-PDF, D14, D09) and `nonpdf`
- images postponed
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
- **Citation:** `"{doc_title}, p. {page}"` with `page` = physical PDF page (1-based). `printed_page` is informational only and not used in citations. Slides cite `slide n`, sheets cite `sheet, cells`, transcripts cite `mm:ss`.
- **Tables:** table chunks carry `row_role` (`defining` / `reference` / `unknown`). Prefer `defining` rows for product specifications and `reference` rows for compatibility questions.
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
| Milestone | Owner | Content | Status / gate |
|---|---|---|---|
| **M0+M1** | Kushal | Shared engine (Tier 0), 11-key chunks, page Markdown, tables with header paths/units/merged cells/row roles, essential verification, synthetic tests, CLI | **Done (4 Dec), pending commit approval.** 48-page regression pilot kept. |
| **M1b** | Kushal | Critical-source pilot: D12 + D01 (DE/FR/IT) + D08 + gold-source files of the 10 training questions | **Done:** 67 docs / 851 pages, verify 0 errors; under local human review |
| M1 in parallel | Sid | D15 → D02 (EN sections) → D07 bulletins + non-PDF → D04 → D14 → D09 Tier 0, using the engine | starts when the engine commit is pushed |
| **M2** | Nitish | Ingest `pdf_core` chunks; text-to-text retrieval on the 20 development questions | G2 |
| **M3** | both | Fixes from review; targeted OCR / manual recovery of incomplete gold pages; Tier 1 metadata (DoP, bulletin, warranty) | — |
| **M4** | both | Cross-review (≥ 25 each); merge; `eval-dev` | G3/G4 |
| **M5** | Nitish (+ all) | End-to-end retrieval, citations, abstention, language, batch export, latency; freeze before the held-out set | G5 |

Images, postponed categories, Tier 2 facts and Tier 3 (procedures, formulas) follow only once text-to-text retrieval works.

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
| Pages whose visible content is drawn as vector paths (text layer holds only a running header). Pilot: 51 of 851 pages; corpus estimate ≈ 740 pages, mostly D07 | page `partial` + `PAGE_TEXT_SPARSE` issue → targeted OCR / manual recovery for gold pages; corpus-wide OCR postponed |
| Table headers printed above the ruled grid | read from the text band above the grid (`header_source: above_table_text`); headers found for 323 of 464 pilot tables; the rest flagged `TABLE_HEADER_NOT_DETECTED` |
| Measured speed (pilot) | 851 pages in 65–122 s with 3 workers (varies with machine load); worker peak ≈ 225 MB |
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
   - **Your files (priority order):** D15; D02 (English sections first); D07 PDFs + relevant non-PDF files; D04; D14; D09. Deduplicate by `sha256`. Not yours: D12, D01, D08 (Kushal). Postponed: D03, D05, D06, D10, D11, D13.
   - **PDF extraction:** `python -I src/data_processing/cli.py extract --categories D02 D04 D07 D14 D09 --shard pdf_template` (checkpointed; re-runs skip finished documents), then `cli.py verify --shard pdf_template`.
4. **First: D15 spreadsheet Tier 0** in `src/data_processing/nonpdf/xlsx.py`.
   - Every chunk carries the 11 Nitish keys, with `page: null` and a `locator` (`sheet_range`) (Part 1 §3).
   - Header detection (not always row 1); merged cells kept as spans; formula and cached value stored separately; `row_group` chunks (header + about 20 rows); product codes via `common.contract.normalize_product_code`.
   - Write with `common.io.write_doc_cache` + `assemble_shard` into `shards/nonpdf`; run `cli.py verify --shard nonpdf`.
5. **D02 DoPs:** run the engine (Tier 0) → keep every language page (`language` per page/chunk), English sections first for review; then `profiles/dop.py` (Part 2 B.2): DoP number, product type, intended use, AVCP, hEN/EAD/ETA, notified body, performance table, NPD. Render one D02 page that has no text and decide its fallback.
6. **D07 bulletins:** engine Tier 0 for the PDFs; metadata per Part 2 TDS bulletin variant: bulletin year, number, attachments (`attachment_of` relation only when explicit) and explicitly stated supersession. Relevant non-PDF files in D07 (DOCX/PPTX/TXT/SRT/XLSX) through `nonpdf/`.
7. **Then D04 ETAs, D14 warranty templates + metadata (Part 2 CERT-6), D09 contacts.** Images are postponed.
8. **Rules:**
   - Write only to `$SFS_KB_DIR/shards/pdf_template` and `shards/nonpdf`.
   - Never commit data, outputs, images or review sheets.
   - Hand shards to Nitish only by a private local transfer.
   - Change `common/`, `schema/`, `pdf_engine/` and `verify/` only by agreement with Kushal.
   - Commit code to your own branch; a PR into `feature/data-retrieval` follows after review.
9. **Definition of done per delivery:**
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
