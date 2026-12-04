> **Note (added 4 Dec, evening):** this review was written *before* extraction, against the team plan `NeonBerg_Data_Workflow.docx`. Since then both corpora exist; see `docs/PIPELINE.md` §6.4–6.5 for their checked status. Product-sheet routing, page convention and pilot recommendations below still apply.

# Review: NeonBerg SFS data-processing workflow

Review of *NeonBerg | SFS data-processing workflow* (team handover, 4 Dec 2026), checked against the extracted dataset (`SFS_HackApertus_Basel_2026/`, 819 files) and the 20 development questions. Every fact below was checked against the files, not assumed.


---

## TL;DR

1. **Six of the 15 folder categories are wrong.** The most important case: **D12 is the Product Sheets folder (57 PDFs, zero DoPs)** but the plan sends it through Sid's DoP template pipeline. Redo the allocation before the batch run.
2. **Page citations are settled: cite the physical PDF page.** The golden answers use physical pages, and printed page numbers match them. Drop the printed-page and page-label work for now.
3. **Too much scope for the time left.** Nothing is extracted yet and the submission is tomorrow at 14:30. Cut to a text + tables v1, ordered by question value (see §4).
4. **Images: skipped today, added tomorrow** once text-to-text works. Today, only record where images are, so adding them later is cheap (see §5).
5. **The pilot should cover the gold sources of the 20 training questions**, not ETA, contact sheet and warranties. Then the pipeline can be evaluated end to end today.

---

## 1. What to keep (the strong parts)

- Provenance on every fact (source, location, raw value, original units) and a `verification_status` separate from `provenance`.
- Unverified material never supports a confident numeric answer. That's exactly what SFS asked for ("not documented beats a guess").
- Domain traps already named: **NPD is not zero**, never infer supersession from file timestamps, keep ambiguous numbers like `1,250` as strings, and keep table rows tied to their headers.
- One shared PDF parser, no duplicate implementations.
- Test set held out until freeze; batch runner with timestamps and p50/p95 latency.
- Data, extracted text, embeddings and assets stay out of Git.

Keep all of this. The points below concern **correctness of the category mapping, priorities and scope**, not the principles.

---

## 2. Must fix: folder categories (verified)

The plan's file counts match the real folders one to one, so the anonymized IDs map exactly:

| ID | Plan's inferred category | **Actual folder** | Files / pages | Consequence |
|---|---|---|---|---|
| D01 | Catalogues | Catalogues (DE / FR / IT) | 3 / 590 | OK |
| D02 | Multilingual DoPs | DoPs | 101 / 2,121 | OK |
| D03 | Environment/compliance | EPDs | 3 / 42 | OK |
| D04 | ETAs | ETA | 2 / 39 | OK |
| D05 | Certificates/approvals | FM CoC documents | 25 / 25 | OK |
| D06 | Product photographs | FR Images | 67 / – | OK |
| **D07** | Mixed library | **FR Infos** (year folders 2015–2024; 192 PDF + 129 docx/pptx/xlsx/srt/txt/jpg) | 321 / 3,712 | These are the **technical bulletins**. Supersession logic belongs here, and the folder name gives bulletin number + year (`2022_003 isotak sleeves on torched applications`). |
| **D08** | Installation instructions | **Hardboard pre-drilling recommendations** (Fermacell, DensDeck, Knauf Aquapanel, Rockwool) | 4 / 7 | Gold source for FS-006, relevant to FS-X05. Small but high value. |
| **D09** | Training sheet | **International contact sheet** | 1 / 2 | Useful for "refer to sales / web shop" answers. |
| D10 | Technical manuals | Operating instructions (BSA, IF240, IT260, isoweld-B) | 4 / 1,052 | OK. 1,052 pages because they are multilingual (isoweld-B alone is 562 pages). |
| **D11** | Technical data sheet | **Partial safety factors γM (Roof Calculator)** | 1 / 18 | Design-related. Low priority; never compute from it. |
| **D12** | DoPs and other PDFs | **Product Sheets** (01 System & Product Overview, 02 Fasteners, 03 Sleeves, 04 Stress Plates, 05 Tools & Accessories, 06 Sika Private Label) | 57 / 213 | **The most valuable folder** (SFS deep dive, slide 5). Contains **zero DoPs**. Needs the table/product pipeline, not DoP templates. |
| D13 | Design/calculation guide | Roof Calculator FM calculations | 1 / 28 | OK |
| **D14** | DoPs, short forms | **Warranties** (10 / 15 / 20 years) | 227 / 454 | The 227 near-identical files SFS warned about. Extract **one template + metadata** (membrane, term, product), don't fully process them. |
| D15 | Spreadsheet | isoweld Pull-through Values | 1 / – | OK. Header in row 4, values per membrane (PVC/TPO/EPDM). |

**Consequence for the allocation:** Sid's "385 DoP PDFs" are really 101 DoPs + 57 product sheets + 227 warranties, and Kushal currently has none of the product sheets. Suggested split:

| Owner | Folders | Why |
|---|---|---|
| **Kushal** (table-heavy critical path) | Product Sheets (57 / 213 pp) → DE catalogue (246 pp) → Hardboard (4 / 7 pp) → FR and IT catalogues (136 + 208 pp) | Most of the questions are answered by product-range and combination tables in these. |
| **Sid** (templates + non-PDF) | DoPs (EN, maybe DE, block only) · isoweld xlsx + all non-PDF files in FR Infos · FR Infos PDFs with bulletin metadata · ETA · Warranties as template + metadata · contact sheet | Template-like or structured formats, as originally intended. |
| Later / whoever is free | Operating instructions (EN section only), EPDs, FM CoC, γM, Roof Calculator FM | No development question needs them. |
| Tomorrow, after text pipeline | FR Images + embedded images | See §5. |

---

## 3. Must fix: citations and "defining rows"

### 3.1 Page convention: settled
Checked against the golden answers:

- DE catalogue: golden "S. 139" is physical page 139, golden "S. 203" is physical page 203. The printed page numbers match the physical pages.
- BS-6,1 product sheet: golden "p. 2" is physical page 2.

**Decision: `page` = physical 1-based page; cite it as-is.** Leave `printed_page` / `pdf_page_label` in the schema as `null` and don't spend time on offset verification. Note that the DE (246 pp), FR (136 pp) and IT (208 pp) catalogues are **different editions with different page numbering**, so always cite the catalogue in the language you actually retrieved from.

### 3.2 Article numbers appear on many pages: mark the defining row
In the DE catalogue, article no. **1814780 appears on 10 pages** and **1756723 on 7 pages**. The golden answers cite only the page with the product's **own range table** (S. 139, S. 203); the others are cross-references in combination tables.

- Add `row_role: "defining" | "reference"` (or similar) to `records.jsonl` / `tables.jsonl`. Use `defining` when the row is in the product's own range table (designation + length + article no. + packing unit).
- Retrieval and lookups should prefer the defining row and cite its page. Otherwise the bot cites a valid but "wrong" page and loses source-accuracy points.

### 3.3 Format of the source string
SFS's preferred citation format (deep dive, slide 6): `Product Sheet BS-6,1 | EN | V3.01, p. 2 (Product Range)`. Every chunk must carry enough metadata to produce it: `doc_title`, `language`, `version`, `page`, `section`. Extract `version` from the file name where present (`_EN_V3.01`).

---

## 4. Scope: cut to a v1 that can ship tomorrow

The plan describes 8 output files, gates G0–G5, cross-review, image linkage with two independent pieces of evidence, handling for 32k embedded images, OCR, image input and offline mode. That's more than a week of work. With nothing extracted yet, v1 should be:

**Must-have (today):**
- `manifest.jsonl`: hash, path, aliases, owner, doc metadata.
- `chunks.jsonl`: page-level chunks, tables as markdown **with the header repeated in every chunk**, the 11 agreed keys + `chunk_id`, `locator`, `warnings`.
- `tables.jsonl` / `records.jsonl`: **only for product-range, combination and pre-drilling tables** (designation, length, article no., packing unit, clamping range, substrate, compatible items, `row_role`).
- `issues.jsonl`: failed or unverified pages, so nothing is silently dropped.

**Postponed or cut:**
- Images and embedded diagrams (tomorrow, §5).
- OCR, and user image input.
- DoP language blocks other than EN (and maybe DE). DoPs hold 19 languages per file; indexing all of them makes answers repeat.
- Full warranty extraction (template + metadata only).
- Operating instructions beyond the EN section.
- EPD, FM CoC and γM detail fields.
- Generated summaries.
- Reconciling the 45-page difference.
- Manual cross-review of 20–30 records each. Do a quick check on the gold-source pages instead (§6).

**Priority by question value** (do in this order; stop wherever time runs out):

| Tier | Source | Used by (dev questions) |
|---|---|---|
| 1 | Product Sheets (incl. System & Product Overview) | FS-003, 004, 009, 030, 032, X01, X07, X09 |
| 1 | DE catalogue (Flachdach-Katalog 2025) | FS-X01, X02/X03, X05, X06, X07, X10 (pp. 11, 12, 121, 139, 192, 203) |
| 1 | Hardboard pre-drilling recommendations | FS-006, X05 |
| 2 | isoweld Pull-through Values (xlsx) | Pull-through values per membrane (deck slide 8) |
| 2 | DoPs (EN block only) | Declared values ("what is approved") |
| 2 | ETA | FS-X08 (coating) |
| 2 | FR Infos with bulletin number + year | FS-X04 (FR_Info 2022_003) |
| 3 | FR / IT catalogues, operating instructions (EN), transcripts (SRT) | Multilingual questions, tools/installation |
| 4 | Warranty metadata, EPDs, FM CoC, γM, Roof Calculator FM, contact sheet | Rare. The contact sheet is 1 page, so include it for "refer to sales" |

---

## 5. Images: skipped today, ready to add tomorrow

Agreed: no image extraction today. To keep adding them tomorrow cheap:

- In `pages.jsonl`, keep the **image locations** the parser already sees (page, bounding box, object id). Don't render or deduplicate yet.
- **FR Images file names already contain product codes** (e.g. `PSI_Concrete_Thick insu_R50_TIA-T25-6,3.jpg`). Tomorrow's first step is simply linking by normalised product code from the filename, flagged as a candidate.
- Note the exact duplicate subfolder `FR Images/Product- and system images/New folder/`. Deduplicate by SHA-256 as planned.
- Tomorrow, only after the text pipeline passes the evaluation: (1) filename-based links for FR Images, (2) embedded diagrams on Tier 1 pages only, (3) optional captions marked `provenance: generated`.

---

## 6. Schema and extraction pointers

1. **Product code normalisation.** `BS-6,1` (DoPs, catalogue) vs `BS-6.1` (product sheet file names) vs `BS-6,1×300` / `BS-6,1x300`. Store the raw designation **and** a normalised `products` list (e.g. canonical `BS-6,1`, plus the length as a separate field). Same for `TIA-T25-6,3`, `FI-R-20×70n`, `RP50n`, etc. Agree on one normalisation function and share it as code, so extraction and retrieval use the same one.
2. **Tables.** Header repeated in every chunk; merged cells expanded; units kept with values; footnotes attached to their rows. A split table row like `300 | 2156413 | 500` is useless without its header.
3. **DoPs.** Detect the language blocks inside each file and keep only EN (and maybe DE). Keep the declaration ID and the characteristic, value and NPD rows as records.
4. **FR Infos.**
   - Take the bulletin number and year from the folder name (`2022_003 …`).
   - Mark files inside a bulletin folder that aren't the bulletin itself (e.g. `manual_teknik_bituver_it.pdf`, a third-party manual) as **attachments** of that bulletin, with lower ranking.
   - Record supersession only when the text says so.
5. **Warranties.** One `warranty_template` chunk per term (10/15/20 years) plus a metadata record per file (membrane, term, product).
6. **Excel.** Read with openpyxl from the real header row (row 4 in the isoweld file); one record per product × membrane; values kept as raw strings plus parsed numbers.
7. **Language.** Product sheets are mostly EN; catalogues are DE/FR/IT. Tag language per chunk (DoPs and manuals are mixed within one file). The bot answers in the user's language but cites the original document.
8. **Quality check.** Instead of a broad manual review, check **every gold-source page of the 20 development questions** against the rendered PDF: the BS-6,1 sheet p. 2 and p. 5, the System Overview p. 1, Hardboard Knauf p. 2, the FI-R-20 sheet p. 3, the TIA-T25-6,3 sheet p. 3, DE catalogue S. 11, 12, 121, 139, 192 and 203, FR_Info 2022_003, and ETA 23-0859 p. 4. If these are right, the pipeline is likely right; if not, fix the parser before the batch run.

---

## 7. Pilot (replaces the current one)

Current pilot: D04/D08/D09 + a warranty sample. That's mostly low-value files, and it barely touches the gold sources. Replace it with these exact files:

- `Product Sheets/01 System & Product Overview/System and Product Overview_FR fastening systems_EN_V4.01.pdf`
- `Product Sheets/02 Fasteners/BS-6.1_Product Sheet_EN_V3.01.pdf`
- `Product Sheets/02 Fasteners/TIA-T25-6.3_Product Sheet_EN_V3.01.pdf`
- `Hardboard recommendations/2026_01_06 Hardboard pre-drilling recommendations_Knauf_Aquapanel_en.pdf`
- `Product Sheets/03 Sleeves/FI-R-20n_Product Sheet_EN_V3.01.pdf` (FS-X01 cites p. 3)
- `Catalogues/DE/SFS_Flachdach_Katalog_2025_DE_WEB.pdf` (at least pp. 10–15, 119–123, 135–145, 190–194, 200–205)
- `FR Infos/2022/2022_003 isotak sleeves on torched applications/FR_Info 2022_003 isotak sleeves on torched applications.pdf`
- `ETA/ETA 23-0859-v2-2026-04-14.pdf`
- `DoPs/Fasteners/TIA-T25-6,3_Declaration of Performance.pdf` (to test DoP language-block handling)
- `isoweld Pull-through Values/*.xlsx` (to test the Excel path)

With these, the RAG pipeline can run the training questions end to end **today**, before the full batch.

---

## 8. Retrieval and answer side (for awareness)

- **Hybrid search.** Use Qwen embeddings plus BM25 or keyword search. Embeddings handle codes like `TIA-T25-6,3` or `1814780` poorly; keyword search finds them exactly.
- **Exact lookups.** Questions like "article no. → name" (FS-X06) or "longest length + material no." (FS-003) should query `records.jsonl` (e.g. SQLite) directly instead of going through embeddings.
- **Latency.** The 2-second target isn't realistic with Apertus 70B via the gateway plus retrieval. Measure and report the real p50/p95, and keep the 8B as a fast option if needed.
- **Qwen.** Fine for embeddings; the Apertus requirement applies to the generator. Confirm with the organisers once.
- **Confidence label.** The expert-reviewed answers end with a confidence label ("KI Konfidenz: Hoch / Mittel / Niedrig") and sometimes "the list may not be complete". Copy that pattern; it directly serves the "handling of uncertainty" score.
- **Answer types to test.** Answer (exact facts + page), not documented (prices, price list), out of scope (wind load, insulation, BS-6,1 on concrete), clarifying question (sleeve and screw not named).

---

## 9. Process

- **Push the schema and scripts.** The plan references `src/data_processing/kb_output_schema.md` and `src/data_investigation/`, but the team repo only contains `src/.gitkeep`. Push code and schema (no data) so everyone works from the same contract.
- **The contract test (G0) should be tiny.** Nitish's ingest script reads one synthetic `chunks.jsonl`, which takes 15 minutes. Don't block on enums; make them configurable.
- **Suggested timeline:**
  - **Today:** G0 (30 min) → pilot on the §7 files → Nitish runs the 20 training questions on the pilot → Tier 1 full extraction.
  - **Overnight / early tomorrow:** Tier 2.
  - **Tomorrow morning:** Tier 3, then images (§5) once text-to-text is green.
  - **~12:00:** freeze, run the 5-question test set once.
  - **14:30:** submit.
- **Open decisions that can be closed now:**
  - Page convention: physical page (§3.1).
  - DoP languages: EN only, maybe DE.
  - OCR: not in v1.
  - Images: tomorrow.
  - Chunk size: one page or one table per chunk, split only if too long, with the header repeated.
