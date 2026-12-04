# verified-corpus

Extracted SFS knowledge base (JSONL + Markdown), published under the organizers' written approval.
No raw documents, original images, caches, logs or review files are included.

| File | Content |
|---|---|
| `chunks*.jsonl` | Retrieval chunks. Nitish's 11 keys first (`doc_id, doc_title, doc_type, language, version, date, file_path, page, section, products, text`), then extensions (`chunk_id, content_type, locator, row_role, provenance, verification_status, ...`). Large files are split into `name.part-NNN.jsonl`; read all parts. |
| `manifest.jsonl` | One record per unique document (`doc_id = d_ + sha256[:16]`; duplicates collapsed into `file_paths`). |
| `pages.jsonl` | One record per physical PDF page / sheet / slide, with `status` (ok, partial, failed, blank). |
| `tables.jsonl` | Tables with header paths, units, rows (raw and merged-cell expanded), `table_role` / `row_roles`, footnotes. |
| `products.jsonl` | One record per normalized product key, with every evidence location (derived, unverified). |
| `images.jsonl` | Image metadata only (no image files). |
| `issues.jsonl` | Extraction issues (sparse pages, missing text layers, unverified tables, ...). |
| `markdown/<doc_id>.md` | Full document in reading order; page markers as HTML comments. |
| `validation_summary.json` | Record counts, status counts, verification results, file sizes and hashes. |

Citations: `page` is the physical page, starting at 1, for PDFs. For xlsx it is the sheet index, for pptx the slide number, and 1 for docx/srt/txt. `locator` gives the exact sheet, range, slide or time range.
Only chunks with `verification_status = verified` passed the automated checks. `unverified` chunks are usable but flagged, and failed pages have no chunks.

OCR: pages whose text layer was missing, sparse or garbled were OCR'd locally with Tesseract 5.4 (deu/eng/fra/ita).
OCR chunks have `ocr: true`, `chunk_id` suffix `:oNN`, `verification_status: unverified` and the engine/confidence in `locator`.
Images: `images.jsonl` holds PDF-embedded image metadata (with `page_product_keys`, inferred from the same page) and
standalone image files (`origin: standalone_file`, `product_associations` only where a file-name token matches a product key found in the documents).
