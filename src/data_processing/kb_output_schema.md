# NeonBerg knowledge-base contract, Part 1: records, IDs, chunking, verification (v1.1)

This version is reconciled with Nitish's chunk interface and the team decisions of 4 Dec 2026. The documents fit together like this:

| Document | Contents |
|---|---|
| [kb_category_profiles.md](kb_category_profiles.md) (Part 2) | category features, evidence and checks |
| [docs/NeonBerg_Data_Workflow.md](../../docs/NeonBerg_Data_Workflow.md) | team handover: findings, ownership, milestones, instructions |
| this file (Part 1) | the shared technical reference that every extractor writes to |

All examples are **synthetic**. The generated knowledge base holds SFS content and stays outside the repo (`$SFS_KB_DIR`).

---

## 0. Principles

1. **Evidence first.** Every structured item points to a source location: document, physical page or locator, and a bounding box, cell or quote.
2. **Raw values are kept.** Parsed numbers, ISO dates and normalised units are *derived* fields next to the original string.
3. **Provenance** is one of:
   - `extracted`: verbatim
   - `derived`: deterministic transformation
   - `inferred`: rule-based relationship
   - `generated`: LLM or vision-model output; optional, kept separate, never verified
4. **`verification_status`** is one of:
   - `verified`: all applicable checks passed. This means the checks passed, not that the content is guaranteed to be true.
   - `unverified`: indexed, but flagged.
   - `failed`: never indexed. The source reference is kept for fallback.
5. **Nothing is invented and nothing is silently dropped.**
   - Unknown values are `null` or `[]`.
   - Every physical page or source unit has a record.
   - Content that can't be mapped stays in full in the chunk text.

## 1. Output layout

```
$SFS_KB_DIR/
  shards/pdf_core/ | shards/pdf_template/ | shards/nonpdf/      one writer each
    manifest.jsonl    documents (one per unique SHA-256)
    pages.jsonl       every physical page / slide / sheet / paragraph block / transcript window
    chunks.jsonl      indexable chunks: Nitish's 11 keys + extensions (§3)
    tables.jsonl  facts.jsonl  images.jsonl  relations.jsonl
    procedures.jsonl  warnings.jsonl  formulas.jsonl            (Part 2 INST/CALC)
    issues.jsonl      failures/warnings with fallback route
    markdown/<doc_id>.md
    assets/images/  assets/renders/                             (renders only for selected pages)
    run.json          versions, config, counts, timings
  merged/             written only by `kb merge` after validation; Nitish reads only this
    (same files) + products.jsonl + chunks.json (JSON array export) + qa_summary.json
```

The workflow doc calls the atomic fact file `records.jsonl`. It is `facts.jsonl` here.

## 2. Identifiers and enumerations

| Field | Rule |
|---|---|
| `doc_id` | `d_` + first 16 hex of the file's SHA-256. Exact duplicates share one `doc_id`, and every path is kept in `file_paths`. |
| `chunk_id` | `{doc_id}:p{page:04d}:c{n:02d}`; non-PDF `{doc_id}:{locator}:c{n:02d}` |
| `page_id`, `table_id`, `image_id` | `{doc_id}:p{page:04d}`, `…:t{n:02d}`, `…:i{n:02d}`; standalone image `i_` + 16 hex of SHA-256 |
| `fact_id`, `relation_id`, `issue_id`, `procedure_id`, `warning_id`, `formula_id` | prefix + 16 hex content hash (`f_`, `r_`, `e_`, `pr_`, `w_`, `fo_`) |
| `product_key` | `pk_` + normalised identifier (§7.3) |
| `language` | uppercase ISO 639-1 (`DE`, `EN`, `FR`, `IT`, … any detected) or `UNKNOWN`. All languages are kept; retrieval prioritises DE/EN/FR/IT. |
| `doc_type` | `catalogue`, `product_sheet`, `fr_info`, `dop`, `eta`, `certificate`, `warranty`, `environmental`, `manual`, `calculation_guide`, `sds`, `training`, `presentation`, `transcript`, `excel`, `image`, `other`. Mapping to profiles is in Part 2 §A.1. `calculation_guide` and `sds` are additions that Nitish must confirm. |
| `provenance` | `extracted`, `derived`, `inferred`, `generated` |
| `verification_status` | `verified`, `unverified`, `failed` |
| `locator.kind` | `pdf_page`, `slide`, `sheet_range`, `docx_block`, `time_range`, `image` |

## 3. Chunk record: Nitish's interface (mandatory from Tier 0)

The **11 top-level keys are mandatory and spelled exactly as below** on every indexable chunk. Extensions follow them.

```json
{
  "doc_id": "d_5c1e9a0b7f3d2e64",
  "doc_title": "Product Sheet EXAMPLE-01",
  "doc_type": "product_sheet",
  "language": "EN",
  "version": "V3.01",
  "date": "2024-03-01",
  "file_path": "Example Folder/EXAMPLE-01_EN.pdf",
  "page": 2,
  "section": "Product Range",
  "products": ["EXAMPLE-01", "9900123"],
  "text": "**Technical data EXAMPLE-01**\n\n| Article no. | Ø [mm] | L [mm] |\n|---|---|---|\n| 9900123 | 5,5 | 25 |\n\n¹) for steel substructure t ≥ 1,5 mm",

  "chunk_id": "d_5c1e9a0b7f3d2e64:p0002:c03",
  "content_type": "table",
  "row_role": "defining",
  "embed_text": "Product Sheet EXAMPLE-01 › Product Range | p. 2\n**Technical data EXAMPLE-01** …",
  "section_path": ["Product Range"],
  "locator": {"kind": "pdf_page", "page": 2, "bbox": [42.0, 310.5, 553.2, 512.8]},
  "pdf_page_label": null,
  "printed_page": "2",
  "printed_page_status": "candidate",
  "file_paths": ["Example Folder/EXAMPLE-01_EN.pdf"],
  "doc_title_source": "first_page_heading",
  "version_source": "page_footer", "date_raw": "01.03.2024", "date_precision": "day", "date_source": "page_footer",
  "product_keys": ["pk_EXAMPLE-01", "pk_9900123"], "products_provenance": "derived",
  "table_ids": ["d_5c1e9a0b7f3d2e64:p0002:t01"], "image_ids": [], "fact_ids": [],
  "part": {"index": 1, "of": 1}, "tokens": 96, "overlap_tokens": 0,
  "ocr": false, "provenance": "extracted", "verification_status": "verified", "warnings": [],
  "schema_version": "1.1", "record_type": "chunk"
}
```

| Key | Rule (never invented; `null` / `[]` when unknown) |
|---|---|
| `doc_id` | §2 |
| `doc_title` | Title from the PDF title page or heading, DOCX/PPTX title, or sheet name. The file-name stem is a fallback only, with `doc_title_source: "file_name"`. |
| `doc_type` | §2 enum. Rule-derived (Part 2 §A), with a private manual override. |
| `language` | Language of **this chunk**, falling back to the page's language. Otherwise `UNKNOWN`. |
| `version` | Version or revision string from an **explicitly labelled line** in the document (e.g. `Version 3`, `V3.01`, `Rev. 2`) or an **explicit file-name pattern** (`_V3.01`, `-Rev2`), with `version_source` (`page N` or `file_name`). Otherwise `null`. |
| `date` | Document issue or revision date as printed. ISO at the printed precision (`2024`, `2024-03`, `2024-03-01`), with `date_raw`, `date_precision` and `date_source`. Otherwise `null`. **Never** filesystem dates or PDF creation metadata; PDF metadata is kept separately in `manifest.pdf_metadata`. |
| `file_path` | Dataset-relative path of the primary copy (first in sorted order). All copies go in `file_paths`. |
| `page` | **Physical 1-based PDF page.** `null` for non-PDF sources, which use `locator` instead. |
| `section` | Nearest heading text (raw). The full path goes in `section_path`. |
| `products` | Product identifiers or designations **exactly as written** in this chunk or its table, matched by the agreed identifier shapes (§7.3). Normalised forms go in `product_keys`. |
| `text` | Exact extracted Markdown. Shown and quoted in answers. Embed `embed_text`, which is `text` with a context prefix. |

**Page numbers (team decision 4 Dec):** the citation convention is the **physical PDF page `page`, starting at 1**.
- `pdf_page_label` (the PDF's internal label) and `printed_page` (a header/footer number, `printed_page_status: "candidate"`) are kept as separate informational fields. Printed-page offsets are not verified and never replace `page` in citations.

**Chunking** (configurable):
- **Size:** target **512–768 tokens** with **~80 tokens overlap** between consecutive text chunks **of the same physical page**. A chunk never crosses a page boundary. Token counts use the embedding model's tokenizer when available; otherwise characters ÷ 4, recorded in `run.json`.
- **Boundaries:** break at headings first, then paragraphs, then sentences.
- **Tables:**
  - A table that fits stays as one chunk.
  - Otherwise it is split by **whole rows**. Each part repeats the caption, header rows, unit row, and the conditions and footnotes that apply.
  - Tables get no overlap; the repeated headers serve that purpose.
- **Non-PDF chunks** never cross a slide, sheet range, DOCX section or transcript window (60–90 s).

## 4. Other record types (summary; examples are in Part 2)

| File | Key fields |
|---|---|
| `manifest.jsonl` | `doc_id`, `sha256`, `file_path`, `file_paths`, `category` (D-label), `owner_shard`, `doc_title`, `doc_type` + `doc_type_rule` (`category_default` first), `profile`, `languages`, `version` + `version_source`, `date` (+ raw/precision/source), `pdf_metadata`, `pages`, `coverage` {ok, partial, failed, blank}, `tiers_completed`, `extractor`, `verification_status`, `null_reasons`; bulletins (D07) add `bulletin` {`year`, `number`, `raw`, `source`} |
| `pages.jsonl` | `page_id`, `doc_id`, `page` (physical), `page_index` (0-based), `pdf_page_label`, `printed_page`, `printed_page_status`, `page_class`, `language`, `n_chars`, `text_sha1`, `chunk_ids`, `table_ids`, `image_ids`, `ocr`, `ocr_mean_conf`, `render_path` (selected pages only), `status` (`ok`, `partial`, `failed`, `blank`), `warnings` |
| `tables.jsonl` | `table_id`, `page`, `bbox`, `caption`, `header_rows`, `header_source` (`grid_rows`, `above_table_text`, `not_detected`), `external_header`, `data_start_row`, `subject_axis`, `columns` [{`col`, `header_path`, `header_raw`, `unit_raw`, `unit`, `unit_source`}], `identifier_columns`, **`table_role` + `row_roles`** (`defining`, `reference`, `unknown`; derived, with `table_role_rule`), `cells` [{r, c, text, bbox, agrees}], `rows` (raw; `null` = part of a merged cell), `rows_expanded` (derived: merged values repeated), `merged_cells` [{r, c, owner}], `markdown`, `footnotes`, `method`, `verification` |
| `facts.jsonl` | `subject` {type: product, document, family or size_designation; key; id_raw}, `property` {key, label_raw}, `value` {raw, kind, number, min, max, op, text}, `unit` {raw, normalized, source}, `qualifiers` [{key, raw, source, evidence}], `evidence` [{doc_id, page or locator, table_id, value_cell, subject_cell, header_cell, bbox, quote}], `provenance`, `verification_status`, `verification` |
| `relations.jsonl` | `type` (§4.1), `source`, `target`, `provenance`, `rule`, `evidence` [], `candidates_considered`, `verification_status` |
| `images.jsonl` | `image_id`, `origin` (standalone, pdf_embedded, docx_embedded, pptx_embedded), `doc_id`, `page`, `bbox`, `sha256`, `file_paths`, `width`, `height`, `asset_path`, `visual_type` (derived), nearby caption text (extracted), `caption_generated` (optional, generated) |
| `issues.jsonl` | `code`, `severity`, `doc_id`, `page`/`locator`, `record_ids`, `detail`, `fallback` (`ocr`, `vlm`, `render_review`, `manual`, `template_parser`, `none`), `resolved` |
| `products.jsonl` (merged only) | `product_key`, `identifiers` [raw + kind + fact_ids], `names`, `family`, `properties` {key: [values with fact_id, doc, page, status]}, `conflicts` [§7.4], `documents` [roles], `images` [verified relations], `verification_status` |

### 4.1 Relation types

| Type | When it is created |
|---|---|
| `variant_of` | Variant → family. Part 2 CAT-3. |
| `document_covers_product` | Document → product |
| `assessed_under` | DoP → ETA |
| `document_language_version_of` | A document in another language with the same identifiers, version or number |
| `table_continues_on` | Table → its continuation on a later page |
| `procedure_for_product` | Procedure → product |
| `step_has_figure` | Installation step → figure |
| `requires_tool` | Product → tool |
| `image_depicts_product` | Rules in Part 2 B.12 |
| `supersedes` / `superseded_by` | **Only when explicitly stated** in a document ("replaces", "ersetzt", "remplace", "sostituisce", revision tables) or proven by an identical document number with a higher printed version. Never inferred from dates or file metadata. |
| `attachment_of` | Bulletin attachment → bulletin, only when explicit (named in the bulletin, or the attachment names the bulletin number) |

## 5. Markdown (`markdown/<doc_id>.md`)

YAML front matter carries the document-level Nitish keys:
- `doc_id`, `doc_title`, `doc_type`, `languages`, `version`, `date`
- `file_path`, `file_paths`, `category`, `profile`
- `verification_status`, `extractor`

The body uses these markers:

```markdown
<!-- page 12 | label: xii | printed 10 (candidate) | id d_…:p0012 | class text | status ok -->
<!-- table d_…:p0012:t01 | status verified | method pdfplumber.lines -->
<!-- image d_…:p0012:i01 | 1200x800 -->
<!-- page 207 | id d_…:p0207 | class scanned_image_no_text | status failed -->
> **[Page 207: no text layer — pending OCR fallback (issue e_…)]**
<!-- slide 3 -->  <!-- sheet Products rows 1-40 -->  <!-- t=00:01:30-00:02:45 -->
<!-- generated: doc_summary | model … | not evidence -->
```

Chunk `text` must equal the corresponding Markdown span (checked by `kb verify`), so only **chunks** are indexed, never both the chunks and the Markdown.

## 6. Shared PDF engine interface

```
src/data_processing/
  schema/      *.schema.json (one per record_type)     common/   ids.py normalize.py io.py md.py chunking.py
  pdf_engine/  engine.py pages.py tables.py images.py ocr.py render.py
  profiles/    classify.py + one rules module per profile (cat.py dop.py eta.py cert.py env.py inst.py calc.py …)
  nonpdf/      xlsx.py docx.py pptx.py transcripts.py images.py        verify/  checks + merge + review_sample + eval_dev
  cli.py       kb extract | kb verify | kb merge | kb review-sample | kb eval-dev
```

```python
class PdfEngine:
    def __init__(self, cfg: EngineConfig): ...      # chunk 512–768 tok, overlap 80, table strategy, image filter, ocr=off|on
    def extract(self, path: Path, *, file_paths: list[str], category: str) -> DocResult: ...

@dataclass
class DocResult:  doc: dict; pages: list[PageResult]; issues: list[dict]      # len(pages) == physical page count, always
@dataclass
class PageResult: page: dict; text: str; blocks: list[Block]; tables: list[dict]; images: list[dict]
                  # Block = text line/paragraph with bbox, font size, bold flag, reading-order index

class ProfileRules(Protocol):                       # Part 2 profile = rules, not a parser
    name: str; doc_types: set[str]
    def tier1(self, doc: DocResult) -> list[dict]: ...   # document facts
    def tier2(self, doc: DocResult) -> list[dict]: ...   # table/product facts, relations
    def tier3(self, doc: DocResult) -> list[dict]: ...   # procedures, warnings, formulas

def build_chunks(doc: DocResult, cfg) -> list[dict]          # emits the §3 record, Tier 0
def write_shard(records, shard_dir) -> None                  # idempotent per doc_id; re-run replaces that doc
```

- Template documents (D02, D12, D14) use the same engine plus the `profiles/dop.py` rules.
- Embedded-image extraction consumes `PageResult.images` (page, bbox, pixel size, object index), so the PDF is never parsed twice.
- `ocr.py` and `render.py` run only for pages that fail the text checks, or that are selected as complex (§8).

## 7. Verification

### 7.1 Automatic gates (`kb verify`; `kb merge` refuses a shard with any error-level finding)

| # | Gate | Check |
|---|---|---|
| 1 | Schema | JSON Schema per record type, enums, **Nitish's 11 keys present with correct types**, unique IDs |
| 2 | Source and locator | SHA-256 matches the inventory. `file_path` exists in the dataset. `page` ≤ page count. Locators resolve. All referenced IDs exist. |
| 3 | Coverage | Every unique source file has a manifest record. Every physical page or unit has a pages record (`ok`, `partial`, `failed` or `blank`). Per page, chunk text minus overlap = page text, so nothing is lost or duplicated. |
| 4 | Extraction failure | Empty or near-empty text against page class. More than 30% replacement or private-use characters marks the page garbled. Empty tables, invalid JSON, missing Markdown. → page `failed` + issue with fallback. |
| 5 | Identifiers | The raw ID appears verbatim in its evidence. The shape is on the agreed list. An ID matching several products is `ID_AMBIGUOUS`. Normalisation is reversible. |
| 6 | Numbers and units | `value.raw` is an exact substring of the cell or quote. The parse round-trips. The unit's source is recorded. A column uses one unit. No conversion in extracted fields. Ambiguous separators → `ambiguous`. |
| 7 | Row/column binding | The value cell, the subject cell in the same row (or column for transposed tables) and the header cell in the same column exist, with spans resolved. Cell text must lie inside the cell bbox. Suspect tables are cross-checked against an **independent** source: pypdfium2 text cropped to the region, or a rendered page for review. Matching the same parser's output does not count. |
| 8 | Conditions | Footnote markers resolve on the same page. Conditions from the caption or headers are attached. Otherwise `QUALIFIER_UNRESOLVED` → `unverified`. |
| 9 | Metadata and dates | `date` is consistent with `date_raw` and its precision. Version strings appear in their source. No date comes from file metadata. |
| 10 | Duplicates | One `doc_id` or `image_id` per SHA-256, with all paths kept. Language versions and near-duplicates become relations and are never merged. |
| 11 | Markdown ↔ JSON | Chunk text = Markdown span, and the front matter matches the manifest. |
| 12 | Images | Relations follow Part 2 B.12. Asset hashes are checked. |
| 13 | Gating | `failed` → not indexed. `unverified` → indexed with a flag; it must never support a confident numeric answer. Comparisons and "same material" answers use `verified` facts only. |

**Synthetic regression fixtures** (committed, synthetic only) exercise the main error cases:
- swapped row values
- wrong page
- decimal ambiguity (`1,250`)
- missing unit
- NPD
- invalid JSON
- duplicate ID
- empty page
- ambiguous image link
- unresolved footnote
- transposed table
- a missing Nitish key

### 7.2 Printed pages, certificates and images (policy)
- **Printed pages:** informational `candidate` only; offsets are not verified (team decision) and never used for citations. PDF labels never count as printed numbers.
- **Certificates:** validity dates are extracted facts. They **do not** establish whether a certificate was withdrawn or superseded. Answers must say that current validity is not confirmed by the documents.
- **Images:** see Part 2 B.12. An explicit, unambiguous source association (e.g. a caption or table cell naming exactly one product next to the image) is enough. Otherwise at least two independent evidence signals are required. A file name or visual similarity alone is never enough.

### 7.3 Normalisation (`common/normalize.py`, derived, versioned)
- **Identifiers:** one shared function, `common.contract.normalize_product_code`, used by every extractor.
  - The raw designation is always kept (`products`); the key (`product_keys` = `pk_` + key) only removes presentation differences: case, dash variants, decimal comma between digits, `x`/`×` between digits, spacing.
  - Variant distinctions are preserved: `QX-6,1` = `qx 6.1` → `QX-6.1`, but `QX-6,1` ≠ `QX-6,10`, and `…-5,5x25` ≠ `…-5,5x32`.
  - `products` (strict) holds article numbers next to an article-number label or from an identifier table column. Other identifier-shaped tokens go to `product_candidates` (derived, unverified). Standards (`EN …`, `ISO …`, `DIN …`) are excluded.
- **Table row roles** (derived): `defining` = the document's own specification rows (identifier column in a product sheet or catalogue table); `reference` = compatibility/accessory rows (caption, header or section mentions compatible/suitable/accessories/setting tool and DE/FR/IT equivalents); otherwise `unknown`. Answers prefer `defining` rows for specifications and `reference` rows for compatibility.
- **Numbers:**
  - Decimal comma `^\d+,\d{1,2}$` in DE, FR or IT text.
  - English thousands separator `^\d{1,3}(,\d{3})+$`.
  - Anything else ambiguous → `ambiguous`.
  - Ranges, inequalities, tolerances, scientific notation and fractions keep their raw form plus structured parts.
- **Units:** an alias table (`[mm]`, `mm` → `mm`; `N/mm2` → `N/mm²` …). An unknown unit keeps its raw string with `normalized: null`.
- **`property_key`:** a multilingual header map (Werkstoff, Material, Matériau, Materiale → `material`). Unmapped headers get `null`, and `label_raw` is always kept.

### 7.4 Conflicts across languages, versions and documents
1. When the same `product_key` and `property.key` have differing values, they are first recorded as `conflict_candidate`.
2. Before a candidate is declared a contradiction, the merge checks in order:
   - **revision:** different `version` or `date` → `superseded_candidate`, not a contradiction
   - **units:** the same value in different units → `unit_difference`
   - **applicability:** different qualifiers, such as a different substrate, size or condition → `different_conditions`
3. Only what remains becomes `conflict_confirmed`. It is listed in `products.conflicts` and the answer must cite both sources or abstain. Nothing is silently resolved.

### 7.5 Manual cross-validation
- Each extraction owner reviews **at least 25 representative records** from the other's shard: `kb review-sample --shard X --n 25 --seed N`.
- **The sample is stratified across:**
  - complex tables
  - certificates and DoPs
  - multilingual pages
  - OCR pages
  - latest revisions
  - image links
  - non-PDF records
  - failed pages
- All development gold-source pages are added on top of the 25.
- **Method:** the reviewer compares against the **rendered original page, row or cell**, not only against the extracted text. Results go in a private CSV: item, correct, error type, note.
- **Acceptance:** zero wrong value↔product or value↔property bindings among verified facts. Any such error → the rule is fixed, the affected documents are re-run, and a fresh sample is drawn. A sample review never labels the whole corpus "manually verified".

### 7.6 Evaluation with permitted questions only
- `kb eval-dev` uses the 10 training and 10 extra-training questions only. The 5 test questions stay held out until freeze.
- **It checks:**
  - the gold source page exists with `status: ok`
  - must-have facts are present verbatim in chunks or verified facts
  - the answers to "not in the documents" questions are not contradicted
- The report contains aggregate counts only.

## 8. OCR and page renders (approved in principle; dependency needs confirmation before install)

**Proposed dependency:**
- **Engine:** Tesseract OCR 5.x (Apache-2.0), installed locally with `winget install UB-Mannheim.TesseractOCR`, with the German, French and Italian language data. If they aren't bundled, copy `deu`, `fra` and `ita` `.traineddata` from the official `tessdata_fast` repository into the tessdata folder.
- **Python wrapper:** `pytesseract` (Apache-2.0) in the `neonberg-sfs` environment.
- **Check:** `tesseract --list-langs` must show `deu eng fra ita`.
- **Not used:** OCRmyPDF, because it depends on Ghostscript (AGPL), and no GPU or cloud OCR.

**Use:**
- **Pages:** only pages classified `scanned_image_no_text` or `text_garbled`, plus pages a reviewer flags. Each is rendered with pypdfium2 at 300 dpi and OCR'd with `-l deu+eng+fra+ita` (or the detected language) to TSV with word boxes and confidences.
- **Labelling:** OCR text is `provenance: extracted` with `ocr: true` and `ocr_mean_conf`. OCR'd chunks are `unverified` until a rendered spot-check. **OCR-derived numeric facts are never verified automatically.**
- **Renders:** pages flagged as complex (tables that fail gate 7, formulas, OCR pages, diagrams) are rendered at 150–200 dpi to `assets/renders/`, referenced by `pages.render_path`. Not every page is rendered.
