"""Rebuild the tables of the SFS PDFs with Docling (layout model + TableFormer).

Plain PDF text extraction reads a table as one stream of words, so the answer model cannot tell which value
belongs to which row and column (the Knauf pre-drilling matrix, the TIA combination table, the System
Overview). Docling finds each table and rebuilds its grid. Cell text is taken from the PDF text layer (no OCR,
no generation), so values are copied, never invented.

Output artifacts/tables.jsonl, one line per table:
  {file_path, page, index, n_rows, n_cols, grid: [[{"t": text, "ch": col header, "rh": row header}, ...]], markdown}
Merged cells are repeated in every grid position they cover; "hr" = number of leading column-header rows.
Docling gives up on very large grids (e.g. the 34×26 System Overview matrix hits its decode limit and is kept
as one cell). For such pages a pdfplumber fallback reads the ruled grid instead, with extra vertical borders
where the table has no outer frame (otherwise the first and last columns are lost). Its "src" is "pdfplumber".
Resumable: files already in the output are skipped.

Runs on a GPU node, offline. Docling lives in its own venv (.venv-docling) and its models are downloaded on a
login node first:  docling-tools models download layout tableformer -o <DOCLING_MODELS>
    .venv-docling/bin/python -m sfs_rag.tables [--only SUBSTRING ...]
"""
import argparse
import json
import time

from . import config

CATEGORIES = {"product_sheets", "catalogues", "application_recommendations", "technical_assessments",
              "design_references"}


def pdf_documents():
    for line in open(config.SID_CORPUS / "documents.jsonl", encoding="utf-8"):
        d = json.loads(line)
        if d["category"] in CATEGORIES and d["source_path"].lower().endswith(".pdf"):
            yield d


def converter():
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import AcceleratorOptions, PdfPipelineOptions, TableFormerMode
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions(artifacts_path=str(config.DOCLING_MODELS), do_ocr=False, do_table_structure=True)
    opts.table_structure_options.mode = TableFormerMode.ACCURATE
    opts.table_structure_options.do_cell_matching = True
    opts.accelerator_options = AcceleratorOptions(device="cuda", num_threads=8)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})


def table_rows(table):
    """Grid of {"t", "ch", "rh"}; a merged cell is repeated in every position it spans."""
    data = table.data
    grid = [[{"t": "", "ch": False, "rh": False} for _ in range(data.num_cols)] for _ in range(data.num_rows)]
    for c in data.table_cells:
        text = " ".join((c.text or "").split())
        for r in range(c.start_row_offset_idx, c.end_row_offset_idx):
            for k in range(c.start_col_offset_idx, c.end_col_offset_idx):
                grid[r][k] = {"t": text, "ch": bool(c.column_header), "rh": bool(c.row_header)}
    return grid


def _header_rows(grid):
    n = 0
    for row in grid:
        if any(c["t"] for c in row) and all(c["ch"] for c in row if c["t"]):
            n += 1
        else:
            break
    return n or 1


def plumber_tables(pdf_path, page_no):
    """Ruled tables of one page via pdfplumber, with side borders added from the words beside the frame."""
    import pdfplumber

    out = []
    with pdfplumber.open(pdf_path) as pdf:
        pg = pdf.pages[page_no - 1]
        words = pg.extract_words(keep_blank_chars=True)
        for t in pg.find_tables():
            x0, top, x1, bottom = t.bbox
            inside = [w for w in words if top - 2 <= w["top"] and w["bottom"] <= bottom + 2]
            left = [w["x0"] for w in inside if w["x1"] < x0 + 5]
            right = [w["x1"] for w in inside if w["x0"] > x1 - 5]
            extra = ([min(left) - 2] if left else []) + ([max(right) + 2] if right else [])
            tab = pg.find_tables({"explicit_vertical_lines": extra, "intersection_tolerance": 5})
            tab = max(tab, key=lambda tt: len(tt.rows) * len(tt.rows[0].cells)) if tab else t
            raw = tab.extract()
            if len(raw) < 2 or len(raw[0]) < 2:
                continue
            # header rows: leading rows without a label in the first two columns
            body = next((i for i, r in enumerate(raw) if any(r[k] for k in range(min(2, len(r))))), 0)
            grid = []
            for i, r in enumerate(raw):
                row = []
                for k, v in enumerate(r):
                    if v is None:  # merged cell: header spans run left to right, label spans top to bottom
                        v = (row[k - 1]["t"] if k else "") if i < body else (grid[i - 1][k]["t"] if i else "")
                    row.append({"t": " ".join((v or "").split()), "ch": i < body, "rh": False})
                grid.append(row)
            out.append(grid)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None, help="process only files whose path contains one of these")
    ap.add_argument("--out", default=str(config.TABLES))
    args = ap.parse_args()
    done = set()
    try:
        for line in open(args.out, encoding="utf-8"):
            done.add(json.loads(line)["file_path"])
    except FileNotFoundError:
        pass
    docs = [d for d in pdf_documents() if not args.only or any(s in d["source_path"] for s in args.only)]
    conv = converter()
    t0 = time.time()
    with open(args.out, "a", encoding="utf-8") as out:
        for n, d in enumerate(docs, 1):
            if d["source_path"] in done:
                continue
            t = time.time()
            try:
                res = conv.convert(config.RAW_DATASET / d["source_path"], raises_on_error=False)
                doc = res.document
            except Exception as e:  # one bad PDF must not stop the run
                print(f"[{n}/{len(docs)}] FAILED {d['source_path']}: {e}", flush=True)
                continue
            count, fallback_pages = 0, set()
            for i, tab in enumerate(doc.tables):
                grid = table_rows(tab)
                page = tab.prov[0].page_no if tab.prov else None
                if len(grid) < 2 or not grid or len(grid[0]) < 2:
                    if page:
                        fallback_pages.add(page)
                    continue
                out.write(json.dumps({
                    "file_path": d["source_path"], "page": page, "index": i, "src": "docling",
                    "n_rows": len(grid), "n_cols": len(grid[0]), "hr": _header_rows(grid), "grid": grid,
                    "markdown": tab.export_to_markdown(doc=doc)}, ensure_ascii=False) + "\n")
                count += 1
            for page in sorted(fallback_pages):
                try:
                    grids = plumber_tables(config.RAW_DATASET / d["source_path"], page)
                except Exception as e:
                    print(f"  pdfplumber failed on p{page}: {e}", flush=True)
                    continue
                for j, grid in enumerate(grids):
                    out.write(json.dumps({
                        "file_path": d["source_path"], "page": page, "index": 1000 + j, "src": "pdfplumber",
                        "n_rows": len(grid), "n_cols": len(grid[0]), "hr": sum(c["ch"] for c in (r[0] for r in grid)),
                        "grid": grid, "markdown": ""}, ensure_ascii=False) + "\n")
                    count += 1
            if count == 0:  # remember files without tables, so a resumed run skips them
                out.write(json.dumps({"file_path": d["source_path"], "page": None, "index": -1, "n_rows": 0,
                                      "n_cols": 0, "grid": [], "markdown": ""}) + "\n")
            out.flush()
            print(f"[{n}/{len(docs)}] {count:3d} tables, {time.time() - t:5.1f}s  {d['source_path']}", flush=True)
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
