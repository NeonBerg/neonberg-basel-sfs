# NeonBerg knowledge-base contract, Part 2: category profiles (v1.1)

This is a companion to [kb_output_schema.md](kb_output_schema.md) (Part 1: records, Nitish's chunk keys, IDs, chunking and verification).
Part 1 takes precedence where they overlap.
v1.1 changes:
- `doc_type` mapping
- conflict policy
- certificate validity
- bulletins and warranties
- step numbering
- formula preservation
- image rule
- field names aligned with Part 1 (`verification_status`, uppercase `language`)

Evidence locations in the examples are written as `page_number` (= Part 1 `page`).
All identifiers, values, names and dates below are **synthetic**.
The category counts come from the aggregate investigation. Document types there were assigned by keyword rules, so the counts are approximate.

---

## A. How profiles work

**One engine, many profiles.** Every document runs through the same pipeline (Part 1 §6). A **profile** is a set of rules layered on top: it adds structured extraction and its own checks. It never replaces the generic output. A profile is configuration plus small rule functions, not a separate parser.

```
PdfEngine / non-PDF readers ──► Tier 0  pages, chunks, tables, Markdown, images     (every document, always)
                               │
                 profile = classify(doc)  (doc_type rules + private manual override list)
                               ▼
                         Tier 1  document metadata fields   (label:value, front page)
                         Tier 2  table/product facts        (rows × columns × conditions)
                         Tier 3  procedures, warnings, formulas, indicator matrices
```

- **Delivery order:** Tier 0 for **all** categories goes to Nitish first. Tiers 1–3 are added incrementally to the same shard and never block Tier 0.
- **Nothing is discarded.** Content that no profile maps stays complete in `chunks`, `tables` and the Markdown. Table columns with no mapping keep `property_key: null`. Label:value lines that don't map stay in chunk text.
- **Mandatory (M) and optional (O) fields:**

  | Field | Expected? | If not found |
  |---|---|---|
  | **M** | Required by the document type's regulation or format, so expected | `null` + warning `FIELD_NOT_FOUND`. Never guessed. The document still passes. |
  | **O** | Extracted when present | Nothing is logged |

  No profile assumes that every feature exists in every document.
- **Profile assignment:**
  - `manifest.profile` and `profile_provenance` are `derived` from rules.
  - Wrong assignments are corrected through a **private** override CSV, which sets `profile_provenance: manual`.
  - If the rules are unsure, the generic profile `GEN` applies (Tier 0 only) and the document gets the issue `PROFILE_UNCERTAIN`.

### A.1 Profile index

| Profile | Document type | Nitish `doc_type` | Where (aggregate, approximate) | Owner |
|---|---|---|---|---|
Corrected 4 Dec after Nitish's review (category defaults in `common/categories.py`; per-file exceptions via the private override list):

| Profile | Document type | Nitish `doc_type` | Where | Owner · priority |
|---|---|---|---|---|
| TDS | product-sheet PDFs | `product_sheet` | **D12 (57 PDFs, 213 pages; zero DoPs)** | Kushal 1 |
| CAT | catalogue PDFs | `catalogue` | D01 (3: DE first, then FR/IT) | Kushal 2 / 4 |
| INST | pre-drilling guidance; long manuals | `manual` | D08 (4); D10 (postponed) | Kushal 3 |
| SHEET | spreadsheet workbook | `excel` | D15 (1); D07 (9) | Sid 1 |
| DOP | DoP documents | `dop` | **D02 only** (English sections first) | Sid 2 |
| TDS (bulletin variant) | bulletin PDFs + attachments | `fr_info` | D07 (192 PDFs + non-PDF) | Sid 3 |
| ETA | ETA documents | `eta` | D04 (2) | Sid 4 |
| CERT (warranty) | warranty documents | `warranty` | **D14 (227)** | Sid 5 |
| GEN | contact list | `other` | D09 (1) | Sid 6 |
| CALC | safety-factor tables; design guide | `calculation_guide` | D11 (1), D13 (1) | postponed |
| ENV | environment/compliance documents | `environmental` | D03 (3) | postponed |
| CERT | certificate/approval documents | `certificate` | D05 (25) | postponed |
| SDS, TRAIN | safety data sheet and training attachments | `sds`, `training`, `presentation`, `transcript` | inside D07 (attachments) | Sid (with D07) |
| IMG | image files | `image` | D06/D07 | postponed |

### A.2 Shared building blocks used by all profiles

**Conditions (`qualifiers`).** These apply to every fact. A value is never stored without the conditions its source states.

```json
"qualifiers": [
  {"key": "base_material", "raw": "concrete C20/25, cracked", "source": "table_caption",
   "evidence": {"page_number": 14, "bbox": [40, 610, 560, 626]}},
  {"key": "footnote", "raw": "¹) for steel substructure t ≥ 1,5 mm", "marker": "¹", "source": "footnote",
   "evidence": {"page_number": 14, "bbox": [40, 120, 400, 132]}}]
```

- **Allowed `source` values:** `table_caption`, `column_header`, `row_header`, `row_group_header`, `section_heading`, `footnote`, `same_sentence`, `document_scope`.
- **Footnote markers** (¹ ² * a) †) in a cell or header are linked to the footnote with the same marker **on the same page**. If no match is found → `FOOTNOTE_UNRESOLVED` and the fact is `unverified`.

**Variants and article numbers.**
- A **product family** (e.g. `XF-100`) has **variants**. Each variant is one table row, identified by an article number and/or a designation (e.g. `XF-100-5.5x25`).
- Each identifier becomes its own `product_key`. Two keys are linked only by an explicit `variant_of` relation, and only when the family name is the row group header or section heading of that row.
- Variant attributes (Ø, L, coating, pack quantity) are facts on the variant, not on the family.

**Value kinds** (extends Part 1 §4, facts):
- `number`, `range`, `inequality`, `tolerance`, `text`, `ambiguous`
- `date`: ISO date is derived; the raw string is kept
- `npd`: "No Performance Determined", "NPD", "keine Leistung festgelegt" and similar. These are **never** turned into a number or empty value.
- `enum`: e.g. AVCP system `2+`, coating class `C4`
- `boolean_text`: e.g. "yes" or "–", with the raw string kept

---

## B. Profiles

Each profile lists:
1. Features: **M**/**O**, subject, value kind, method
2. Relations
3. Evidence required
4. Category checks (in addition to Part 1 §7)
5. Typical errors and fallback
6. Synthetic output

### B.1 CAT: Catalogue / brochure

**Features**

| Feature | M/O | Subject | Kind | Method |
|---|---|---|---|---|
| Section / product-family hierarchy | M | document | `section_path` on chunks | font-size heading levels + PDF outline when present |
| Product family name | M | family | text | section heading above the variant table |
| Variant table: article no., designation | M (if a table exists) | variant | text (identifier) | table with an identifier column (shape list, ≥ 90% unique) |
| Dimensions (Ø, L, head Ø, thread, clamping range, drilling capacity) | O | variant | number / range + unit | column header → `property_key`; unit from header, cell or caption |
| Material, coating, corrosion class | O | variant / family | text / enum | column or label:value under the family heading |
| Packaging unit, pack quantity | O | variant | number | column |
| Application / substrate / component thickness | O | family | text + qualifiers | label:value or bullet list under heading → fact `application` |
| Accessories, setting tools | O | family | relation `requires_tool` | table or label:value |
| Approval references (ETA, DoP no.) | O | family / variant | relation `document_covers_product` (inferred) | identifier match to an ETA/DOP doc number |

- **Relations:** `variant_of` (variant→family); `requires_tool`; `document_mentions_product` (catalogue→variant); `document_language_version_of` (DE/FR/IT catalogues, inferred from shared variant tables).
- **Evidence:** each variant fact needs the value cell, the identifier cell in the same row and the header cell in the same column. A family-level fact needs the heading bbox plus a value line in the same section.
- **Checks:**
  - `CAT-1`: each variant row has exactly one identifier cell.
  - `CAT-2`: the unit is constant down a column.
  - `CAT-3`: a family assignment needs the heading immediately above the table on the same page or a continuation-linked page.
  - `CAT-4`: dimension values respect obvious internal relations (e.g. clamping range min ≤ max). A violation is flagged, never corrected.
  - `CAT-5`: values for the same article number in the DE/FR/IT versions are compared. A difference is a `conflict_candidate`. It is confirmed only after checking revision, units and applicability (Part 1 §7.4).
- **Errors and fallback:**
  - Borderless tables → `TABLE_BORDERLESS_SUSPECTED`, Tier 0 only, fallback `template_parser` (a text-alignment strategy).
  - Icons and pictograms carrying meaning (e.g. a corrosion symbol) → not extracted; the image is stored with page bbox and the issue `fallback: vlm`.
  - Two-column layout mixing families → checked by `CAT-3`.
- **Synthetic output**

```markdown
<!-- page 34 | printed 32 | id d_c0a1…:p0034 | class text | status ok -->
## Self-drilling screws
### XF-100 — stainless steel A2
Application: sheet metal on steel substructure, total thickness 2 × 0,75 – 2 × 1,25 mm.

<!-- table d_c0a1…:p0034:t01 | status verified -->
| Article no. | Designation | Ø [mm] | L [mm] | Clamping range [mm] | Pack |
|---|---|---|---|---|---|
| 9900123 | XF-100-5.5x25 | 5,5 | 25 | 0 – 8 | 500 |
| 9900124 | XF-100-5.5x32 | 5,5 | 32 | 4 – 15 | 500 |
```
```json
{"record_type": "fact", "subject": {"type": "product", "product_key": "pk_9900124", "id_raw": "9900124", "id_kind": "article_number"},
 "property": {"key": "clamping_range", "label_raw": "Clamping range [mm]"},
 "value": {"raw": "4 – 15", "kind": "range", "min": 4, "max": 15}, "unit": {"raw": "[mm]", "normalized": "mm", "source": "column_header"},
 "qualifiers": [{"key": "section", "raw": "XF-100 — stainless steel A2", "source": "section_heading"}],
 "evidence": [{"page_number": 34, "table_id": "d_c0a1…:p0034:t01", "value_cell": [2, 4], "subject_cell": [2, 0], "header_cell": [0, 4]}],
 "provenance": "extracted", "verification_status": "verified"}
{"record_type": "relation", "type": "variant_of", "source": {"product_key": "pk_9900124"}, "target": {"family": "XF-100"},
 "provenance": "inferred", "rule": "CAT-3 heading-above-table", "verification_status": "verified"}
```

### B.2 DOP: Declaration of Performance (EU construction products regulation, Annex III structure)

**Features**

| Feature | M/O | Subject | Kind | Method |
|---|---|---|---|---|
| DoP number | M | document | text | label:value ("DoP No.", "Leistungserklärung Nr.") on the first page of each language section |
| Unique identification code of the product type | M | document → product | text | label:value; also `document_covers_product` |
| Intended use(s) | M | document | text | numbered section text |
| Manufacturer (name, address) | M | document | text | numbered section |
| Authorised representative | O | document | text | numbered section |
| System of assessment (AVCP) | M | document | enum (`1`, `1+`, `2+`, `3`, `4`) | label:value |
| Harmonised standard **or** EAD + ETA number | M (one of) | document | text | label:value; ETA number → relation to the ETA document if present |
| Notified / technical assessment body (name, number) | M (unless AVCP 4) | document | text | label:value |
| **Declared performance table**: essential characteristic, performance, harmonised technical specification | M | document (→ product) | number / range / `npd` / text + unit | table with 3+ columns; one fact per row |
| Signatory, place, date of issue | O | document | text / date | label:value on the closing block |
| Language of each section | M | page | language code | page-level detection |

- **Relations:** `document_covers_product`; `assessed_under` (DoP→ETA document, by ETA number); `document_language_version_of` (language sections of the same DoP, by an identical DoP number on different pages).
- **Evidence:**
  - A performance fact needs the characteristic cell, the performance cell and the spec cell, all in the **same row**.
  - Any qualifier (e.g. "for steel t ≥ 1,5 mm") must come from the same row, the row-group header or a resolved footnote.
- **Checks:**
  - `DOP-1`: the DoP number is identical across all language sections of one file. A mismatch → `conflict_candidate` (Part 1 §7.4).
  - `DOP-2`: AVCP is one of the allowed values.
  - `DOP-3`: `npd` values are never parsed.
  - `DOP-4`: every performance row has a non-empty characteristic. A performance without a characteristic → `ID_NOT_IN_ROW`-type error.
  - `DOP-5`: an ETA or standard reference matches its known pattern (`ETA-\d{2}/\d{4}`, `EN \d+(-\d+)*(:\d{4})?`). Anything else → `unverified`.
  - `DOP-6`: numeric performance values are compared across language sections. A difference is a `conflict_candidate` until revision, units and applicability have been checked (Part 1 §7.4).
- **Errors and fallback:**
  - Many language sections per file → handled by tagging each page's language. Facts are kept per language section and deduplicated at merge by (DoP no., characteristic position, value).
  - The single page without text per document seen in the investigation → page `failed` with `fallback: manual`. Check one first; it may hold only a signature or stamp.
  - Two-column form layout (D14) → use block order from the engine. `DOP-4` catches label↔value misalignment.
- **Synthetic output**

```markdown
<!-- page 1 | id d_d0e2…:p0001 | class text | status ok | language EN -->
# Declaration of Performance No. DOP-0000-XF100-EN
1. Unique identification code of the product-type: XF-100
2. Intended use: fastening of steel sheets to steel substructures
...
<!-- table d_d0e2…:p0001:t01 | status verified -->
| Essential characteristic | Performance | Harmonised technical specification |
|---|---|---|
| Characteristic tensile resistance | 4,1 kN | EAD 000000-00-0000 |
| Reaction to fire | Class A1 | EAD 000000-00-0000 |
| Durability | NPD | — |
```
```json
{"record_type": "fact", "subject": {"type": "document", "doc_id": "d_d0e2…"},
 "property": {"key": "dop_performance", "label_raw": "Characteristic tensile resistance"},
 "value": {"raw": "4,1 kN", "kind": "number", "number": 4.1}, "unit": {"raw": "kN", "normalized": "kN", "source": "cell"},
 "qualifiers": [{"key": "assessment_spec", "raw": "EAD 000000-00-0000", "source": "same_row"}],
 "evidence": [{"page_number": 1, "table_id": "d_d0e2…:p0001:t01", "value_cell": [1, 1], "subject_cell": [1, 0], "header_cell": [0, 1]}],
 "provenance": "extracted", "verification_status": "verified"}
{"record_type": "fact", "subject": {"type": "document", "doc_id": "d_d0e2…"},
 "property": {"key": "dop_performance", "label_raw": "Durability"},
 "value": {"raw": "NPD", "kind": "npd"}, "unit": null, "qualifiers": [], "provenance": "extracted", "verification_status": "verified"}
```

### B.3 ENV: Environmental / compliance documents (EPD per EN 15804, REACH/RoHS statements)

**Features**

| Feature | M/O | Subject | Kind | Method |
|---|---|---|---|---|
| Declaration type (EPD / REACH / RoHS / other) | M | document | enum | keyword rule on title and first page |
| Declaration number, programme operator, PCR | M (EPD) | document | text | label:value |
| Issue date, valid until | M (EPD) / O | document | date | label:value |
| **Declared or functional unit** (e.g. "1 kg of fasteners") | M (EPD) | document | text + number + unit | label:value; required for indicators |
| System boundary / modules declared (A1–A3, C1–C4, D) | M (EPD) | document | list | module header row of the indicator table |
| **Indicator matrix**: indicator × module → value, indicator unit | M (EPD) | document (→ products in scope) | number (incl. scientific notation `1,23E-02`) + unit | table: rows = indicators, columns = modules, unit column |
| Products / product groups in scope | M | document → product | relation | scope section; identifiers only by exact match |
| Substances (name, CAS no., concentration, threshold, regulation version) | M (REACH/RoHS) | document | text / number | table or list |
| Verification statement (third-party verifier) | O | document | text | label:value |

- **Relations:** `document_covers_product`; `indicator_per_declared_unit` (implicit: every indicator fact carries the declared unit as a qualifier).
- **Evidence:** the indicator cell, the indicator-name cell in the same row, the module header in the same column, the unit cell in the same row (or a unit column), and the declared-unit statement (page + bbox).
- **Checks:**
  - `ENV-1`: every indicator fact carries a `declared_unit` qualifier. Without it → `unverified`.
  - `ENV-2`: scientific notation round-trips exactly (`1,23E-02` ↔ 0.0123, raw kept).
  - `ENV-3`: the module columns are consistent across all pages of the matrix (continuation tables).
  - `ENV-4`: indicator units are on an allow-list (kg CO₂ eq., kg CFC-11 eq., mol H⁺ eq., kg P eq., MJ, m³ …). Unknown units keep the raw string and are flagged.
  - `ENV-5`: CAS numbers pass the CAS checksum.
- **Errors and fallback:**
  - Rotated or landscape indicator tables → pdfplumber on the rotated page; a shape mismatch → `fallback: manual`.
  - Merged module headers → expanded with `MERGED_CELL_EXPANDED`.
  - The 3 pages without text in this category → `failed` + `fallback: ocr`.
- **Synthetic output**

```json
{"record_type": "fact", "subject": {"type": "document", "doc_id": "d_e7f3…"},
 "property": {"key": "env_indicator", "label_raw": "GWP-total"},
 "value": {"raw": "2,15E+00", "kind": "number", "number": 2.15}, "unit": {"raw": "kg CO2 eq.", "normalized": "kg CO₂ eq.", "source": "unit_column"},
 "qualifiers": [{"key": "module", "raw": "A1-A3", "source": "column_header"},
                {"key": "declared_unit", "raw": "1 kg of fasteners", "source": "document_scope", "evidence": {"page_number": 3, "bbox": [50, 500, 300, 512]}}],
 "evidence": [{"page_number": 6, "table_id": "d_e7f3…:p0006:t01", "value_cell": [1, 2], "subject_cell": [1, 0], "header_cell": [0, 2]}],
 "provenance": "extracted", "verification_status": "verified"}
```

### B.4 ETA: European Technical Assessment

**Features**

| Feature | M/O | Subject | Kind | Method |
|---|---|---|---|---|
| ETA number, date of issue, technical assessment body | M | document | text / date | label:value, front page |
| Trade name(s), product family, manufacturer, plant(s) | M / O | document → product | text | label:value |
| EAD reference, validity / replaces | M / O | document | text | label:value |
| Scope / intended use (base material, loading, environment) | M | document | text + qualifiers | section text |
| **Characteristic resistances** (e.g. tension, shear per size) | O (M for anchor/fastener ETAs) | product variant / size | number + unit + qualifiers | annex tables: rows = parameters, columns = sizes (transposed!) |
| **Installation parameters** (drill Ø, depth, torque, edge distance, spacing, min. thickness) | O | product size | number + unit | annex tables |
| Partial safety factors | O | document / product | number | table / label:value |
| Annex drawings | O | document | image + page reference | image records with bbox |

- **Relations:** `document_covers_product`; `assessed_under` (DoP→ETA); `size_of` (size column → product family).
- **Evidence:** in transposed tables the **subject is the column header** (size), the property is the row header, and the value cell sits at their crossing. The table's orientation (`subject_axis: "columns"`) is recorded in `tables.columns`/`rows` metadata.
- **Checks:**
  - `ETA-1`: the ETA number matches `ETA-\d{2}/\d{4}` and is identical on every page header.
  - `ETA-2`: transposed-table facts need a subject header cell in the same column.
  - `ETA-3`: base-material and loading conditions from the caption or row group are attached as qualifiers. If none can be found but the table caption references conditions → `QUALIFIER_UNRESOLVED`.
  - `ETA-4`: symbols with subscripts (N_Rk, V_Rk, γ_M) keep their raw form. The derived `property_key` comes only from an explicit symbol map.
- **Errors and fallback:**
  - Subscripts flattened by text extraction ("NRk,p") → the raw string is kept, the symbol map tolerates flattening, and otherwise the fact is `unverified`.
  - Multi-page annex tables → continuation links.
- **Synthetic output**

```json
{"record_type": "fact", "subject": {"type": "product", "product_key": "pk_XF-100-M8", "id_raw": "M8", "id_kind": "size_designation"},
 "property": {"key": "char_tension_resistance", "label_raw": "N_Rk,p [kN]"},
 "value": {"raw": "9,0", "kind": "number", "number": 9.0}, "unit": {"raw": "[kN]", "normalized": "kN", "source": "row_header"},
 "qualifiers": [{"key": "base_material", "raw": "cracked concrete C20/25", "source": "table_caption"},
                {"key": "family", "raw": "XF-100", "source": "document_scope"}],
 "evidence": [{"page_number": 15, "table_id": "d_f4b8…:p0015:t01", "value_cell": [3, 2], "subject_cell": [0, 2], "header_cell": [3, 0]}],
 "provenance": "extracted", "verification_status": "verified"}
```

### B.5 CERT: Certificate / approval / test report

**Features**

| Feature | M/O | Subject | Kind | Method |
|---|---|---|---|---|
| Certificate type (conformity, approval, test report, factory production control …) | M | document | enum + raw | title line |
| Certificate / report number | M | document | text | label:value |
| **Issuing authority / body** (name, ID or accreditation no.) | M | document | text | label:value or letterhead block (layout block, not logo) |
| Holder / manufacturer | M | document | text | label:value |
| **Scope**: products, product range, intended use | M | document → product | text + relations | scope section; identifiers by exact match only |
| Standards / test methods | M | document | list of text | regex on standard patterns + label |
| **Issue date, valid until, revision** | M / M (if stated) / O | document | date | label:value; multiple date formats |
| Test results (property, value, unit, condition) | O | product / document | number + unit + qualifiers | table |

- **Relations:** `document_covers_product`; `certifies_against` (doc→standard text).
- **Evidence:** a label:value line (bbox + quote) for every document field. For scope products: the identifier string inside the scope section's bbox.
- **Checks:**
  - `CERT-1`: dates parse unambiguously (`03.04.2025` is DMY in a de/fr/it document; ambiguous `03/04/2025` in English → raw kept, `kind: ambiguous`).
  - `CERT-2`: valid until ≥ issue date.
  - `CERT-3`: `valid_until` is an extracted date, not a validity status. Dates **do not** establish whether a certificate was withdrawn or superseded. Supersession is recorded only from explicit statements (Part 1 §4.1). Answers state that current validity is not confirmed by the documents.
  - `CERT-6` (warranty): warranty ID, issuer, covered products, duration, conditions and exclusions are extracted as document facts with qualifiers. Exclusions are never dropped.
  - `CERT-4`: the issuer comes from a text block, never from a logo.
  - `CERT-5`: scope products link only via exact identifier matches; family names alone → `unverified`.
- **Errors and fallback:**
  - Single-page, table-framed layouts (D05) → label:value pairs inside table cells are handled by a cell-level label:value pass.
  - Scanned certificates → `failed` + `ocr`.
  - Stamps and signatures → ignored; their presence is noted only as an image.
- **Synthetic output**

```json
{"record_type": "fact", "subject": {"type": "document", "doc_id": "d_a19e…"}, "property": {"key": "valid_until", "label_raw": "Valid until:"},
 "value": {"raw": "31.12.2027", "kind": "date", "text": "2027-12-31", "parse_rule": "DMY_dot"},
 "evidence": [{"page_number": 1, "bbox": [320, 140, 520, 152], "quote": "Valid until: 31.12.2027"}], "provenance": "extracted", "verification_status": "verified"}
```

### B.6 TDS: Product / technical data sheet

The features are a single-product version of CAT plus mechanical performance.

| Feature | M/O | Method |
|---|---|---|
| Product name / designation / article numbers | M | heading + identifier table |
| Description, application, substrates | M / O | sections → chunk text; `application` facts with qualifiers |
| Material, coating, corrosion class | O | label:value / table |
| Dimension table (variants) | O | table (CAT rules) |
| Mechanical performance (tensile, shear, pull-out, torque) with conditions | O | table + qualifiers (ETA rules for transposed tables) |
| Approvals referenced | O | relation by identifier match |

**Technical bulletin variant (`doc_type: fr_info`):**

| Feature | M/O | Method |
|---|---|---|
| Bulletin number, date / version | M | label:value / header block |
| Bulletin year and number (`manifest.bulletin` {year, number, raw, source}) | M | header block, else explicit file-name pattern (source recorded) |
| Attachments | O | `attachment_of` relation, only when the bulletin names the attachment or the attachment names the bulletin number |
| Affected products | M | identifier matches → `document_covers_product` |
| Change description, effective scope | M | section text (chunk) + `change_note` document fact |
| Supersedes / replaces reference | O | **explicit statement only** → `supersedes` relation |

- **Checks:**
  - `TDS-1`: exactly one primary product family per document. More than one → `PROFILE_UNCERTAIN`, and the document falls back to CAT rules. CAT-1…5 also apply.
  - `TDS-2`: a bulletin's `supersedes` relation requires the quoted statement as evidence.
- **Errors:** tables on 94% of pages in D11 → table-quality checks dominate; borderless tables → Tier 0 only.

### B.7 INST: Installation instructions and manuals

**Features**

| Feature | M/O | Subject | Kind | Method |
|---|---|---|---|---|
| Procedure (title, ordered steps) | M (if numbered steps exist) | procedure | `procedures.jsonl` | numbered or bulleted step detection in reading order |
| Step parameters (torque, rpm, drill Ø, depth, edge distance, setting time) | O | step → product | number + unit facts | label:value / numbers with units inside the step text |
| **Warnings** (signal word, text, scope) | M (if present) | `warnings.jsonl` | text | signal-word detection (DANGER / WARNING / CAUTION / NOTICE and DE/FR/IT equivalents: GEFAHR / WARNUNG / VORSICHT / HINWEIS; DANGER / AVERTISSEMENT / ATTENTION; PERICOLO / AVVERTENZA / ATTENZIONE) |
| Required tools and accessories | O | procedure | list | section text |
| Figure references within steps | O | step | image IDs | same-page images in step order (`inferred`) |
| Troubleshooting tables | O | document | table facts | table |

- **Relations:** `procedure_for_product` (by identifier or family heading); `step_has_figure` (inferred, same page and order); `warning_applies_to` (procedure / step / document).
- **Evidence:** each step needs its text block bbox. A warning needs the bbox of both the signal word and its text. A step parameter must come from the **same step block**.
- **Checks:**
  - `INST-1`: step numbering is kept **exactly as printed** (`step_label_raw`: "3", "3a", "4.2", "B)"), including intentional gaps and sub-steps (`parent_step`). Only an order that contradicts reading order is flagged (`STEP_ORDER_UNCERTAIN`, procedure `unverified`). Gaps alone are not errors.
  - `INST-2`: a warning must contain its signal word in the source text.
  - `INST-3`: parameters with units are attached only to the step whose block contains them.
  - `INST-4`: long manuals (D10, ~250 pages each) need section paths built from heading levels. A procedure never spans two sections.
- **Errors and fallback:**
  - Steps shown only in figures → Tier 0 text plus images with issue `fallback: vlm`.
  - Multi-column step layouts → engine block order + `INST-1`.
- **Synthetic output**

```json
{"record_type": "procedure", "procedure_id": "pr_1c2d…", "doc_id": "d_b7c1…", "title_raw": "Installation on steel substructure",
 "section_path": ["Installation", "Steel"], "steps": [
   {"step_label_raw": "1", "parent_step": null, "text_raw": "Pre-drill Ø 5,0 mm if the substructure is thicker than 12 mm.", "evidence": {"page_number": 8, "bbox": [50, 600, 540, 626]}, "fact_ids": ["f_9a01…"], "image_ids": []},
   {"step_label_raw": "2", "parent_step": null, "text_raw": "Set the fastener with a screw driver at max. 2 000 rpm.", "evidence": {"page_number": 8, "bbox": [50, 570, 540, 596]}, "fact_ids": ["f_9a02…"], "image_ids": ["d_b7c1…:p0008:i02"]}],
 "warning_ids": ["w_44e0…"], "provenance": "extracted", "verification_status": "verified"}
{"record_type": "warning", "warning_id": "w_44e0…", "doc_id": "d_b7c1…", "signal_word": "WARNING", "signal_word_raw": "WARNUNG",
 "text_raw": "WARNUNG: Schutzbrille tragen.", "language": "DE", "applies_to": {"procedure_id": "pr_1c2d…"},
 "evidence": {"page_number": 8, "bbox": [50, 640, 540, 660]}, "provenance": "extracted", "verification_status": "verified"}
```

### B.8 CALC: Design and calculation guides

**Features**

| Feature | M/O | Subject | Kind | Method |
|---|---|---|---|---|
| **Formulas** (expression, variables with definitions and units) | O | `formulas.jsonl` | text (raw) + derived normalised form | line blocks containing `=` and symbol patterns; "where:" / "mit:" / "avec :" variable lists |
| **Assumptions and conditions** (safety factors, load case, material grades, standards) | O | formula / document | qualifiers / text | "assumptions" / "Voraussetzungen" sections; label:value |
| Load / design tables | O | product / size | number + unit + qualifiers | table (ETA rules, often transposed) |
| Worked examples (input values → result) | O | document | chunk + optional `procedure` | section detection |
| Referenced standards (Eurocodes etc.) | O | document | list | standard-pattern regex |

- **Relations:** `formula_uses_variable`; `table_derived_from_formula` (only if the guide states it; otherwise none).
- **Evidence:** the formula line bbox + `expression_raw`. Each variable definition needs its own bbox. The page number is always kept so the formula can be checked against the rendered page.
- **Checks:**
  - `CALC-1`: a formula is **always kept**, even when its symbols are undefined. If any symbol lacks a definition in the "where" block, the formula is `unverified` with `FORMULA_SYMBOL_UNDEFINED` listing the symbols.
  - `CALC-2`: `expression_raw` is kept exactly. The normalised form is `derived` and never used for computation in v1.
  - `CALC-3`: formulas are never generated or completed by an LLM.
- **Errors and fallback:**
  - Text extraction flattens fractions, sub- and superscripts and Greek letters → raw text kept, formula `unverified`, `fallback: vlm` (render and transcribe later; result `generated` and only usable as unverified).
  - The D13 guide has 12 pages without text and 16 image-backed pages → `ocr`/`vlm` fallback.
- **Synthetic output**

```json
{"record_type": "formula", "formula_id": "fo_7e10…", "doc_id": "d_c9a2…", "expression_raw": "N_Rd = N_Rk / γ_M",
 "variables": [{"symbol": "N_Rd", "definition_raw": "design tension resistance", "unit_raw": "kN", "evidence": {"page_number": 5, "bbox": [60, 400, 400, 412]}},
               {"symbol": "γ_M", "definition_raw": "partial safety factor", "unit_raw": null, "evidence": {"page_number": 5, "bbox": [60, 380, 400, 392]}}],
 "assumptions": [{"raw": "γ_M = 1,5 unless stated otherwise in the ETA", "evidence": {"page_number": 5, "bbox": [60, 360, 500, 372]}}],
 "evidence": {"page_number": 5, "bbox": [60, 430, 300, 446]}, "provenance": "extracted", "verification_status": "verified"}
```

### B.9 SDS: Safety data sheet (16-section format)

| Feature | M/O | Method |
|---|---|---|
| Product identifier, supplier, emergency number (section 1) | M | label:value |
| Hazard classification, H-statements, P-statements, signal word (section 2) | M | regex `H\d{3}`, `P\d{3}(\+P\d{3})*` + text |
| Composition: substance, CAS, concentration range (section 3) | M | table; CAS checksum |
| Remaining sections 4–16 | O | Tier 0 chunks with `section_path` = SDS section number |
| Revision date / version | M | label:value |

- **Checks:** `SDS-1`: the section numbering 1–16 is detected. Missing sections → `FIELD_NOT_FOUND` warnings. Plus CAS checksum and H/P code patterns.

### B.10 TRAIN: Training material (PDF, PPTX, DOCX, transcripts)

| Feature | M/O | Method |
|---|---|---|
| Full text per slide / page / transcript window | M | Tier 0 (slide chunks; transcript windows of 60–90 s with `time_start`/`time_end`) |
| Product mentions | O | exact identifier and family-name matches → `document_mentions_product` (inferred) |
| Procedures and warnings | O | INST rules |
| Speaker notes | O | slide chunk appendix (none were found in the investigation) |

- **Checks:**
  - `TRAIN-1`: a transcript TXT/SRT pair is one document (`source_paths` both). The SRT supplies the timing; the text must agree after removing timing lines.
  - `TRAIN-2`: the identical placeholder transcripts are kept as `document` records with `status: blank` and produce no chunks.
- **Errors:** spoken language is informal → **no** facts are extracted from transcripts in v1. They are evidence chunks only.

### B.11 SHEET: Spreadsheets

| Feature | M/O | Method |
|---|---|---|
| Sheet → `pages` record; table range → `tables` record | M | openpyxl (values **and** formulas read separately) |
| Header rows (not always row 1), merged header cells | M | header detection (first row ≥ 50% text cells); `MERGED_CELL_EXPANDED` |
| Identifier column(s) | M (if present) | ≥ 80% identifier-like and ≥ 90% unique |
| Property columns + units (header or separate unit row) | O | header → `property_key`; unit row detection |
| Row records | M | `row_group` chunks (header + ~20 rows) + facts per identifier row |
| Notes / remarks rows below the table | O | kept as chunk text; footnote markers resolved like PDF |

- **Evidence:** sheet name + cell address (`"B7"`) for the value, the identifier cell and the header cell.
- **Checks:**
  - `SHEET-1`: the cached value and the formula are both stored. A formula cell without a cached value → `unverified` (never computed by us).
  - `SHEET-2`: Excel number formats keep their displayed precision; the raw cell value and the displayed string are both stored.
  - `SHEET-3`: hidden rows and columns are flagged (none were found).
- **Synthetic output**

```json
{"record_type": "fact", "subject": {"type": "product", "product_key": "pk_9900124", "id_raw": "9900124", "id_kind": "article_number"},
 "property": {"key": "length", "label_raw": "Länge (mm)"}, "value": {"raw": "32", "kind": "number", "number": 32, "display_raw": "32"},
 "unit": {"raw": "(mm)", "normalized": "mm", "source": "column_header"},
 "evidence": [{"doc_id": "d_5aa0…", "sheet": "Produkte", "value_cell": "D7", "subject_cell": "A7", "header_cell": "D2"}],
 "provenance": "extracted", "verification_status": "verified"}
```

### B.12 IMG: Standalone and useful embedded images

| Feature | M/O | Method |
|---|---|---|
| Exact identity (SHA-256), all source paths | M | inventory hash |
| Pixel size, format, visual-type heuristic | M | Pillow (measured) |
| Identifier tokens in the file name | O | identifier regex (≥ 5 characters with a digit) |
| Embedded: doc, page, bbox, nearest caption text on the same page | M (embedded) | engine image references + text block below/above within 30 pt |
| Product association | O | rules below |
| Caption / description | O | **generated** only (VLM), never verified |

**Association rules** (relation `image_depicts_product`, `provenance: inferred`):

| Rule | Evidence required | Status |
|---|---|---|
| R-IMG-0 | **Explicit, unambiguous source association**: a caption or label directly attached to the image, or the image inside a table row/cell, naming exactly **one** product | `verified` (single evidence suffices) |
| R-IMG-1 | **Two independent signals** resolving to exactly one product, e.g. a file-name identifier token **and** the same identifier as a verified fact subject | `verified` |
| R-IMG-2 | Embedded image on a page whose variant table has exactly one family heading (image ↔ family, not variant) | `unverified` |
| R-IMG-3 | One non-explicit signal only (e.g. a file-name token), or several candidate products | `unverified` + `IMAGE_LINK_AMBIGUOUS` (candidate only) |
| — | Visual similarity, hash similarity, folder co-location alone | never creates a link |

- **Checks:**
  - `IMG-1`: exact duplicates share one `image_id`.
  - `IMG-2`: dHash near-duplicates are **not** used. The investigation showed they group white-background product shots incorrectly.
  - `IMG-3`: each relation lists `candidates_considered`.
- **Synthetic output**

```json
{"record_type": "relation", "type": "image_depicts_product", "source": {"image_id": "i_77b0…"}, "target": {"product_key": "pk_9900123"},
 "provenance": "inferred", "rule": "R-IMG-1",
 "evidence": [{"type": "file_name_token", "value": "9900123"}, {"type": "verified_fact_subject", "fact_id": "f_0a9d…"}],
 "candidates_considered": 1, "verification_status": "verified"}
```

### B.13 GEN: Generic / unclassified

Tier 0 only (pages, chunks, tables, images, Markdown). Recognised identifiers still populate the chunk's `products` field. There are no structured facts, and the profile can be upgraded later through the override list.

---

## C. Category checks summary (run by `kb verify --profile-checks`)

| Code | Severity | Profiles |
|---|---|---|
| `FIELD_NOT_FOUND` | warning | all (mandatory fields only) |
| `PROFILE_UNCERTAIN` | warning | all |
| `QUALIFIER_UNRESOLVED`, `FOOTNOTE_UNRESOLVED` | warning → fact `unverified` | CAT, DOP, ENV, ETA, TDS, CALC |
| `CONFLICT_CANDIDATE` → `CONFLICT_CONFIRMED` (after revision, unit and applicability checks, Part 1 §7.4) | warning | CAT (language versions), DOP (language sections), all products at merge |
| `PATTERN_MISMATCH` (DoP / ETA / standard / CAS / H-P codes) | warning → `unverified` | DOP, ETA, CERT, ENV, SDS |
| `DATE_AMBIGUOUS`, `DATE_ORDER_INVALID` | warning | CERT, ENV, DOP |
| `STEP_ORDER_UNCERTAIN` (gaps alone are not flagged) | warning | INST |
| `FORMULA_SYMBOL_UNDEFINED` | warning → `unverified` | CALC |
| `TRANSPOSED_TABLE_SUBJECT_MISSING` | error → no fact | ETA, CALC |

---

## D. Delivery tiers (priority for the hackathon deadline)

| Tier | Content | Profiles | Blocking for Nitish? |
|---|---|---|---|
| 0 | pages, chunks (**with all 11 Nitish keys**), tables, Markdown, image references, issues | all | **Delivered first**, all categories |
| 1 | Document metadata (numbers, dates, issuer, scope, AVCP, ETA/EAD references) | DOP, ETA, CERT, ENV, SDS, CAT titles | No (added in place) |
| 2 | Table facts (variants, dimensions, performance, indicators) + products | CAT, TDS, DOP, ETA, ENV, SHEET | No |
| 3 | Procedures, warnings, formulas, image relations | INST, CALC, IMG, TRAIN | No |

When time runs short, Tier 3 is left as Tier 0 evidence (complete text). Nothing is lost; it is just not structured.
