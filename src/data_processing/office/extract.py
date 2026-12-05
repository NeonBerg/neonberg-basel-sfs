"""Native extraction for xlsx / docx / pptx / txt / srt with the same record shapes as the PDF engine.

Source locators (the integer `page` keeps Nitish's contract; `locator` says what it means):
  xlsx  page = sheet index (1-based)      locator {kind: xlsx_sheet, sheet, range}
  pptx  page = slide number               locator {kind: pptx_slide, slide}
  docx  page = 1 (no fixed pagination)    locator {kind: docx_blocks, block_start, block_end}
  srt   page = 1                          locator {kind: srt_cues, start, end}
  txt   page = 1                          locator {kind: txt_lines, line_start, line_end}
Native cell values are read directly (no layout inference): tables carry verification.method = native_structured_cells.
"""
from __future__ import annotations

import datetime as _dt
import re
import time
from pathlib import Path

from data_processing.common.categories import CATEGORY_DOC_TYPES
from data_processing.common.contract import (NITISH_KEYS, SCHEMA_VERSION, ChunkConfig, find_doc_date, find_doc_version,
                                             find_products, header_unit, is_identifier_column, page_id, product_key,
                                             short_hash, table_role)
from data_processing.common.contract import doc_id as make_doc_id
from data_processing.pdf_engine.engine import _lang, _split_long

EXTRACTOR = "neonberg-office-extractor 0.1.0"
FORMAT_DOC_TYPE = {"xlsx": "excel", "pptx": "presentation", "srt": "transcript", "txt": "transcript"}


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else f"{v:.10g}"
    if isinstance(v, (_dt.datetime, _dt.date)):
        return v.isoformat()[:10] if not isinstance(v, _dt.datetime) or v.time() == _dt.time() else v.isoformat()
    return re.sub(r"\s+", " ", str(v)).strip()


def _md_cell(v: str) -> str:
    return (v or "").replace("|", "\\|").strip()


def _md_row(r) -> str:
    return "| " + " | ".join(_md_cell(x) for x in r) + " |"


# ----------------------------------------------------------------------------- unit readers -> blocks
# block: {"kind": "heading"|"text"|"table", "md": str, "level": int, "rows": [[str]], "loc": {...}}
def _xlsx_units(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    units = []
    for ws in wb.worksheets:
        grid = [[_cell(v) for v in row] for row in ws.iter_rows(values_only=True)]
        merged = []
        for rng in ws.merged_cells.ranges:
            r0, c0, r1, c1 = rng.min_row - 1, rng.min_col - 1, rng.max_row - 1, rng.max_col - 1
            merged.append([r0, c0, r1, c1])
            if r0 < len(grid):
                val = grid[r0][c0] if c0 < len(grid[r0]) else ""
                for r in range(r0, min(r1 + 1, len(grid))):
                    for c in range(c0, min(c1 + 1, len(grid[r]))):
                        if (r, c) != (r0, c0) and not grid[r][c]:
                            grid[r][c] = val                  # rows_expanded semantics: merged value repeated
        rows_idx = [i for i, r in enumerate(grid) if any(r)]
        cols_idx = sorted({j for r in grid for j, v in enumerate(r) if v})
        blocks = []
        if rows_idx and cols_idx:
            sub = [[grid[i][j] if j < len(grid[i]) else "" for j in cols_idx] for i in rows_idx]
            ncol = len(cols_idx)
            hdr = next((k for k, r in enumerate(sub) if sum(1 for v in r if v) >= max(2, 0.5 * ncol)), 0)
            for k in range(hdr):                                # title/notes rows above the header -> text
                blocks.append({"kind": "text", "md": " ".join(v for v in sub[k] if v), "loc": {"row": rows_idx[k] + 1}})
            from openpyxl.utils import get_column_letter
            rng = f"{get_column_letter(cols_idx[0] + 1)}{rows_idx[hdr] + 1}:{get_column_letter(cols_idx[-1] + 1)}{rows_idx[-1] + 1}"
            blocks.append({"kind": "table", "rows": sub[hdr:], "header_rows": 1, "caption": ws.title,
                           "merged": merged, "method": "openpyxl", "loc": {"range": rng}})
        units.append({"label": ws.title, "blocks": blocks, "loc": {"kind": "xlsx_sheet", "sheet": ws.title}})
    return units, None


def _pptx_units(path):
    from pptx import Presentation
    prs = Presentation(path)
    units, title = [], None
    for n, slide in enumerate(prs.slides, 1):
        blocks = []

        def walk(shapes):
            for sh in shapes:
                if sh.shape_type == 6 and hasattr(sh, "shapes"):          # group
                    walk(sh.shapes)
                    continue
                if getattr(sh, "has_table", False) and sh.has_table:
                    rows = [[_cell(c.text) for c in r.cells] for r in sh.table.rows]
                    if any(any(r) for r in rows):
                        blocks.append({"kind": "table", "rows": rows, "header_rows": 1, "caption": None, "merged": [],
                                       "method": "python-pptx", "loc": {}})
                elif getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                    txt = "\n".join(p.text.strip() for p in sh.text_frame.paragraphs if p.text.strip())
                    if txt:
                        is_title = sh == getattr(slide.shapes, "title", None)
                        blocks.append({"kind": "heading" if is_title else "text", "md": txt, "level": 2, "loc": {}})
        walk(slide.shapes)
        if slide.has_notes_slide:
            nt = slide.notes_slide.notes_text_frame.text.strip() if slide.notes_slide.notes_text_frame else ""
            if nt:
                blocks.append({"kind": "text", "md": "Notes: " + nt, "loc": {"notes": True}})
        if title is None:
            title = next((b["md"] for b in blocks if b["kind"] == "heading"), None)
        units.append({"label": f"slide {n}", "blocks": blocks, "loc": {"kind": "pptx_slide", "slide": n}})
    return units, title


def _docx_units(path):
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(path)
    blocks, k = [], 0
    for el in d.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(el, d)
            txt = p.text.strip()
            if not txt:
                continue
            k += 1
            st = (p.style.name or "").lower() if p.style is not None else ""
            m = re.match(r"(heading|überschrift|titre|titolo)\s*(\d)", st)
            if m or st == "title":
                blocks.append({"kind": "heading", "md": txt, "level": int(m.group(2)) if m else 1, "loc": {"block": k}})
            else:
                blocks.append({"kind": "text", "md": txt, "loc": {"block": k}})
        elif tag == "tbl":
            k += 1
            t = Table(el, d)
            rows = []
            for r in t.rows:
                try:
                    rows.append([_cell(c.text) for c in r.cells])
                except Exception:
                    continue
            if any(any(r) for r in rows):
                blocks.append({"kind": "table", "rows": rows, "header_rows": 1, "caption": None, "merged": [],
                               "method": "python-docx", "loc": {"block": k}})
    title = (d.core_properties.title or "").strip() or next((b["md"] for b in blocks if b["kind"] == "heading"), None)
    return [{"label": "document", "blocks": blocks, "loc": {"kind": "docx_blocks"}}], title


_SRT_TIME = re.compile(r"(\d{1,2}:\d{2}:\d{2})[,.]\d{1,3}\s*-->\s*(\d{1,2}:\d{2}:\d{2})")


def _read_text(path):
    b = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", "replace")


def _srt_units(path):
    blocks, para, start = [], [], None
    cues = re.split(r"\n\s*\n", _read_text(path).replace("\r\n", "\n"))
    for cue in cues:
        lines = [ln.strip() for ln in cue.strip().split("\n") if ln.strip()]
        m = next((_SRT_TIME.search(ln) for ln in lines if _SRT_TIME.search(ln)), None)
        if not m:
            continue
        txt = " ".join(ln for ln in lines if not _SRT_TIME.search(ln) and not ln.isdigit())
        if not txt:
            continue
        blocks.append({"kind": "text", "md": f"[{m.group(1)}] {txt}", "loc": {"start": m.group(1), "end": m.group(2)}})
    return [{"label": "transcript", "blocks": blocks, "loc": {"kind": "srt_cues"}}], None


def _txt_units(path):
    blocks, cur, start = [], [], 1
    lines = _read_text(path).replace("\r\n", "\n").split("\n")
    for i, ln in enumerate(lines + [""], 1):
        if ln.strip():
            if not cur:
                start = i
            cur.append(ln.strip())
        elif cur:
            blocks.append({"kind": "text", "md": " ".join(cur), "loc": {"line_start": start, "line_end": i - 1}})
            cur = []
    return [{"label": "text", "blocks": blocks, "loc": {"kind": "txt_lines"}}], None


READERS = {"xlsx": _xlsx_units, "pptx": _pptx_units, "docx": _docx_units, "srt": _srt_units, "txt": _txt_units}


# ----------------------------------------------------------------------------- document
def extract_office(path: str, *, sha256: str, file_paths: list[str], category: str, owner_shard: str, fmt: str,
                   cfg: ChunkConfig | None = None) -> dict:
    cfg = cfg or ChunkConfig()
    tok = cfg.tokenizer
    t0 = time.perf_counter()
    did = make_doc_id(sha256)
    file_path = sorted(file_paths)[0]
    name = Path(file_path).name
    res = {"manifest": [], "pages": [], "chunks": [], "tables": [], "images": [], "issues": [], "markdown": ""}

    def issue(code, severity, page=None, record_ids=(), detail="", fallback="none"):
        iid = "e_" + short_hash(did, code, page, detail, *record_ids, len(res["issues"]))
        res["issues"].append({"schema_version": SCHEMA_VERSION, "record_type": "issue", "issue_id": iid, "code": code,
                              "severity": severity, "doc_id": did, "page": page, "record_ids": list(record_ids),
                              "detail": detail, "fallback": fallback, "resolved": False})
        return iid

    base = {"schema_version": SCHEMA_VERSION, "record_type": "document", "doc_id": did, "sha256": sha256,
            "file_path": file_path, "file_paths": sorted(file_paths), "category": category, "owner_shard": owner_shard,
            "format": fmt, "extractor": EXTRACTOR}
    try:
        units, title = READERS[fmt](path)
    except Exception as e:
        issue("DOC_OPEN_FAILED", "error", detail=type(e).__name__, fallback="manual")
        res["manifest"].append({**base, "pages": None, "verification_status": "failed"})
        res["markdown"] = f"---\ndoc_id: {did}\nverification_status: failed\n---\n"
        return res

    all_text = "\n".join(b.get("md") or " ".join(" ".join(r) for r in b.get("rows", [])) for u in units for b in u["blocks"])
    doc_lang = _lang(all_text, 200)
    title_src = "document_title" if title else "file_name"
    title = title or Path(name).stem
    if fmt in FORMAT_DOC_TYPE:
        doc_type, dt_rule = FORMAT_DOC_TYPE[fmt], "format_default"
    else:
        doc_type, dt_rule = CATEGORY_DOC_TYPES.get(category, "other"), "category_default"
    lines = [(i + 1, b["md"]) for i, u in enumerate(units) for b in u["blocks"] if b.get("md")][:400]
    dinfo = find_doc_date(lines, doc_lang)
    vinfo = find_doc_version(lines, name)

    md = ["---", f"doc_id: {did}", f"doc_title: \"{title}\"", f"doc_type: {doc_type}", f"file_path: \"{file_path}\"",
          f"format: {fmt}", f"category: {category}", f"pages: {len(units)}", f"extractor: \"{EXTRACTOR}\"", "---", "",
          f"# {title}", ""]
    n_chunks = 0
    for p, u in enumerate(units, 1):
        pid = page_id(did, p)
        prec = {"schema_version": SCHEMA_VERSION, "record_type": "page", "page_id": pid, "doc_id": did, "page": p,
                "page_index": p - 1, "unit_label": u["label"], "locator": u["loc"], "page_class": f"native_{fmt}",
                "status": "ok", "language": "UNKNOWN", "n_chars": 0, "n_images": 0, "n_paths": 0, "image_coverage": 0,
                "text_coverage": None, "pdf_page_label": None, "printed_page": None, "printed_page_status": None,
                "chunk_ids": [], "table_ids": [], "image_ids": [], "render_path": None, "ocr": None, "warnings": [],
                "text_sha1": None}
        md.append(f"<!-- page {p} | {u['loc']['kind']} {u['label']} | id {pid} -->")
        if fmt in ("xlsx", "pptx"):
            md.append(f"## {u['label']}")
            md.append("")
        unit_text = []
        section, pieces = None, []         # pieces: (kind, text, meta)
        for b in u["blocks"]:
            if b["kind"] == "heading":
                section = b["md"].split("\n")[0][:200]
                txt = "#" * min(b.get("level", 2) + 1, 6) + " " + b["md"].replace("\n", " ")
                md.append(txt)
                md.append("")
                pieces.append(("heading", txt, {"section": section, "loc": b["loc"]}))
                unit_text.append(b["md"])
            elif b["kind"] == "text":
                md.append(b["md"])
                md.append("")
                pieces.append(("text", b["md"], {"section": section, "loc": b["loc"]}))
                unit_text.append(b["md"])
            else:
                rows = b["rows"]
                ncol = max(len(r) for r in rows)
                rows = [r + [""] * (ncol - len(r)) for r in rows]
                hn = 1 if len(rows) > 1 else 0
                tid = f"{pid}:t{len(prec['table_ids']) + 1:02d}"
                columns, id_cols = [], []
                for c in range(ncol):
                    h = rows[0][c] if hn else ""
                    u_raw, u_norm = header_unit(h)
                    columns.append({"col": c, "header_path": [h] if h else [], "header_raw": h or None, "unit_raw": u_raw,
                                    "unit": u_norm, "unit_source": "column_header" if u_raw else None})
                    if hn and is_identifier_column(h, [r[c] for r in rows[hn:]]):
                        id_cols.append(c)
                role, role_rule = table_role(b.get("caption"), " ".join(rows[0]) if hn else "", section, doc_type, bool(id_cols))
                head_md = [_md_row(rows[0]), "|" + "---|" * ncol] if hn else []
                body_md = [_md_row(r) for r in rows[hn:]]
                cap = f"**{b['caption']}**" if b.get("caption") and fmt != "xlsx" else None
                full = "\n".join(([cap] if cap else []) + head_md + body_md)
                md.append(f"<!-- table {tid} | status verified | method {b['method']} -->")
                md.append(full)
                md.append("")
                res["tables"].append({
                    "schema_version": SCHEMA_VERSION, "record_type": "table", "table_id": tid, "doc_id": did, "page_id": pid,
                    "page": p, "bbox": None, "locator": {**u["loc"], **b["loc"]}, "caption": b.get("caption"),
                    "caption_provenance": "extracted" if b.get("caption") else None, "n_rows": len(rows), "n_cols": ncol,
                    "header_rows": hn, "header_source": "grid_rows" if hn else "not_detected", "data_start_row": hn,
                    "external_header": None, "subject_axis": "rows", "identifier_columns": id_cols, "columns": columns,
                    "table_role": role, "table_role_rule": role_rule, "row_role_provenance": "derived",
                    "row_roles": [role] * (len(rows) - hn), "cells": [], "rows": rows, "rows_expanded": rows,
                    "merged_cells": b.get("merged", []), "markdown": full, "footnotes": [], "method": b["method"],
                    "verification": {"method": "native_structured_cells", "cell_text": "verified",
                                     "structure": "header_detected" if hn else "header_not_detected",
                                     "semantics": "not_checked", "cells_compared_with_pdfium": 0, "cells_agree": 0},
                    "provenance": "extracted", "verification_status": "verified" if hn else "unverified", "warnings": []})
                prec["table_ids"].append(tid)
                unit_text.append(full)
                pieces.append(("table", None, {"section": section, "tid": tid, "cap": cap, "head": head_md, "body": body_md,
                                               "role": role, "ids": [[r[c] for c in id_cols] for r in rows[hn:]],
                                               "loc": {**u["loc"], **b["loc"]}}))
        ut = "\n".join(unit_text)
        prec["n_chars"] = len(ut)
        prec["language"] = _lang(ut, 200)
        if not ut.strip():
            prec["status"] = "blank"
        # ---- chunks: text runs packed to <= max tokens with block-level overlap; tables split by whole rows
        out, run, overlap = [], [], 0

        def flush_run():
            if not run:
                return
            joined = "\n\n".join(t for t, _ in run)
            for k, part in enumerate(_split_long(joined, tok, cfg.max_tokens - 4)):
                out.append({"content_type": "text", "text": part, "section": run[-1][1]["section"],
                            "loc": {**u["loc"], "from": run[0][1]["loc"], "to": run[-1][1]["loc"]},
                            "overlap": overlap if k == 0 else 0})

        for kind, text, meta in pieces:
            if kind in ("heading", "text"):
                size = sum(tok(t) for t, _ in run)
                if run and ((kind == "heading" and size >= cfg.heading_break_min_tokens) or size + tok(text) > cfg.max_tokens - 4):
                    flush_run()
                    last = run[-1]                         # whole-block overlap (<= overlap_tokens), never across units
                    carry = kind != "heading" and len(run) > 1 and tok(last[0]) <= cfg.overlap_tokens
                    run, overlap = ([last], tok(last[0])) if carry else ([], 0)
                run.append((text, meta))
            else:
                flush_run()
                run, overlap = [], 0
                fixed = ([meta["cap"]] if meta["cap"] else []) + meta["head"]
                budget = cfg.max_tokens - 4 - tok("\n".join(fixed))
                grp, gids, part = [], [], 0
                for line, ids in zip(meta["body"] or [""], meta["ids"] or [[]]):
                    if grp and tok("\n".join(grp + [line])) > budget:
                        part += 1
                        out.append({"content_type": "table", "text": "\n".join(fixed + grp), "section": meta["section"],
                                    "tid": meta["tid"], "role": meta["role"], "ids": gids, "loc": meta["loc"], "part": part})
                        grp, gids = [], []
                    if line:
                        grp.append(line)
                        gids.append(ids)
                if grp or not meta["body"]:
                    part += 1
                    out.append({"content_type": "table", "text": "\n".join(fixed + grp), "section": meta["section"],
                                "tid": meta["tid"], "role": meta["role"], "ids": gids, "loc": meta["loc"],
                                "part": part if part > 1 else None})
        flush_run()
        for k, c in enumerate(out, 1):
            if not c["text"].strip():
                continue
            cid = f"{pid}:c{k:02d}"
            idv = [v for row in c.get("ids", []) for v in row if v]
            prods, cands = find_products(c["text"], idv or None)
            lang, lsrc = (_lang(c["text"], 200), "chunk") if c["content_type"] == "text" else ("UNKNOWN", None)
            if lang == "UNKNOWN" and prec["language"] != "UNKNOWN":
                lang, lsrc = prec["language"], "page"
            if lang == "UNKNOWN" and doc_lang != "UNKNOWN":
                lang, lsrc = doc_lang, "document"
            rec = {"doc_id": did, "doc_title": title, "doc_type": doc_type, "language": lang, "version": vinfo["version"],
                   "date": dinfo["date"], "file_path": file_path, "page": p, "section": c.get("section"),
                   "products": prods, "text": c["text"],
                   "chunk_id": cid, "content_type": c["content_type"], "language_source": lsrc,
                   "embed_text": " › ".join([title] + ([u["label"]] if fmt in ("xlsx", "pptx") else []) +
                                            ([c["section"]] if c.get("section") else [])) + "\n" + c["text"],
                   "section_path": [c["section"]] if c.get("section") else [], "locator": c["loc"],
                   "pdf_page_label": None, "printed_page": None, "printed_page_status": None,
                   "file_paths": sorted(file_paths), "doc_title_source": title_src, "doc_type_rule": dt_rule,
                   "version_source": vinfo["version_source"], "date_raw": dinfo["date_raw"],
                   "date_precision": dinfo["date_precision"], "date_source": dinfo["date_source"],
                   "product_keys": [product_key(x) for x in prods], "products_provenance": "derived",
                   "product_candidates": cands, "table_ids": [c["tid"]] if c.get("tid") else [], "image_ids": [],
                   "fact_ids": [], "row_role": c.get("role"), "part": c.get("part"), "tokens": tok(c["text"]),
                   "overlap_tokens": c.get("overlap", 0), "ocr": False, "provenance": "extracted",
                   "verification_status": next((t["verification_status"] for t in res["tables"] if t["table_id"] == c.get("tid")), "verified"),
                   "warnings": [], "schema_version": SCHEMA_VERSION,
                   "record_type": "chunk"}
            assert list(rec)[:11] == NITISH_KEYS
            res["chunks"].append(rec)
            prec["chunk_ids"].append(cid)
            n_chunks += 1
        if prec["status"] != "blank" and not prec["chunk_ids"]:
            prec["status"] = "blank"
        res["pages"].append(prec)
    if not n_chunks:
        issue("DOC_NO_TEXT", "warning", detail=f"{fmt} without extractable text", fallback="manual")
    res["manifest"].append({**base, "doc_title": title, "doc_title_source": title_src, "doc_type": doc_type,
                            "doc_type_rule": dt_rule, "doc_type_provenance": "derived", "languages": sorted(
                                {pg["language"] for pg in res["pages"] if pg["language"] != "UNKNOWN"}),
                            "pages": len(units), "page_unit": {"xlsx": "sheet", "pptx": "slide"}.get(fmt, "document"),
                            **vinfo, **dinfo, "verification_status": "verified" if n_chunks else "unverified",
                            "seconds": round(time.perf_counter() - t0, 3)})
    res["markdown"] = "\n".join(md).rstrip() + "\n"
    return res
