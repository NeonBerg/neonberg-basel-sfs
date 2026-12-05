"""Shared PDF engine: Tier 0 extraction (KB contract v1.1).

Sources of truth:
  * text, reading order, font size/weight, char boxes ...... pypdfium2 (text layer of the PDF)
  * table geometry and cell text ........................... pdfplumber (ruling-line tables)
  * independent table check ................................ pypdfium2 text cropped to each pdfplumber cell
Bounding boxes: PDF points, TOP-LEFT origin relative to the MediaBox: [x0, top, x1, bottom].

extract_document() returns plain dicts: manifest, pages, chunks, tables, images, issues, markdown.
It never raises for a bad page; failures become page records with status 'failed' plus an issue.
"""
from __future__ import annotations

import json
import logging
import re
import statistics
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from data_processing.common.contract import (
    NITISH_KEYS, SCHEMA_VERSION, ChunkConfig, classify_doc_type, doc_id as make_doc_id, find_doc_date,
    find_doc_version, find_products, header_unit, is_identifier_column, norm_lang, page_id as make_page_id, product_key,
    short_hash, table_role)
from data_processing.common.categories import CATEGORY_DOC_TYPES

log = logging.getLogger("pdf_engine")
ENGINE_VERSION = "neonberg-pdf-engine 0.2.0"

PRINTED_RE = re.compile(r"^(?:(?:page|seite|p\.|pag\.?|pagina|página)\s*)?(\d{1,4})(?:\s*(?:/|of|von|de|di|sur)\s*\d{1,4})?$",
                        re.IGNORECASE)
FOOTNOTE_RE = re.compile(r"^\s*(\d{1,2}\)|[¹²³⁴⁵⁶⁷⁸⁹⁰]+\)?|[a-z]\)|\*{1,3}|†|note\b|hinweis\b|remarque\b|nota\b|anm\.?)",
                         re.IGNORECASE)
BULLET_RE = re.compile(r"^\s*([•▪◦●■□–\-·])\s+")
FAILED_CLASSES = {"scanned_image_no_text": "ocr", "text_garbled": "ocr", "text_extraction_failed": "ocr",
                  "page_load_failed": "manual"}


@dataclass
class EngineConfig:
    chunk: ChunkConfig = field(default_factory=ChunkConfig)
    heading_size_ratio: float = 1.15
    useful_image_min_px: int = 150
    useful_image_min_pixels: int = 50_000
    repeated_image_page_share: float = 0.3
    printed_page_share: float = 0.8
    lang_min_chars: int = 200
    coverage_ok: float = 0.995
    sparse_text_chars: int = 200          # < this many chars AND many paths/images -> PAGE_TEXT_SPARSE (partial, OCR fallback)
    sparse_text_paths: int = 100
    ext_header_gap_pt: float = 30.0      # band above a ruled grid searched for column headings
    caption_gap_pt: float = 24.0
    footnote_gap_pt: float = 40.0


# ============================================================================ helpers
def _alnum(s: str) -> str:
    return "".join(c for c in (s or "").lower() if c.isalnum())


# pdfium marks a hyphen at a line break as U+0002 (or U+FFFE); the printed glyph is a hyphen
_PDFIUM_HYPHEN = {0x02: "-", 0xFFFE: "-"}
_DASH_TRANS = str.maketrans({c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2212\x02\ufffe\u00ad"})


def _strict(s: str) -> str:
    """Strict cell comparison key: keeps digits, letters, decimal separators, signs, ranges, units and symbols;
    only whitespace is ignored and dash glyph variants (incl. pdfium's line-break hyphen marker) are unified."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", s or "").translate(_DASH_TRANS))


def _clean_pdfium(s: str) -> str:
    return (s or "").replace("\x02", "-").replace("\ufffe", "-").replace("\r\n", "\n").replace("\r", "\n")


def _bad_ratio(text: str) -> float:
    nonws = [c for c in text if not c.isspace()]
    if not nonws:
        return 0.0
    return sum(1 for c in nonws if c == "�" or unicodedata.category(c) in ("Co", "Cc", "Cn")) / len(nonws)


def _classify(nonws, bad, cov, n_img, n_path, n_txt, failed) -> str:
    if failed:
        return "text_extraction_failed"
    if nonws == 0 and n_img == 0 and n_path == 0 and n_txt == 0:
        return "blank"
    if nonws < 20:
        if cov >= 0.5:
            return "scanned_image_no_text"
        return "graphics_low_text" if (n_img or n_path) else "near_blank"
    if bad > 0.3:
        return "text_garbled"
    if cov >= 0.85:
        return "fullpage_image_with_text_layer"
    return "text"


def _lang(text: str, min_chars: int, min_prob: float = 0.90) -> str:
    """Language only when there are >= min_chars letters and langdetect is >= min_prob confident; else UNKNOWN."""
    text = (text or "").strip()
    if sum(c.isalpha() for c in text) < min_chars:
        return "UNKNOWN"
    try:
        from langdetect import DetectorFactory, detect_langs
        DetectorFactory.seed = 0
        best = detect_langs(text[:5000])[0]
        return norm_lang(best.lang) if best.prob >= min_prob else "UNKNOWN"
    except Exception:
        return "UNKNOWN"


def _md_escape_line(s: str) -> str:
    return "\\" + s if s.startswith("#") else s


def _md_cell(v) -> str:
    return ("" if v is None else str(v)).replace("\n", " ").replace("|", "\\|").strip()


# ============================================================================ phase 1: raw page extraction
def _lines(tp, raw, mb) -> list[dict]:
    """Lines in pypdfium2 reading order with bbox (top-left), median font size and bold share."""
    l_mb, _b, _r, t_mb = mb
    n = tp.count_chars()
    out, cur = [], []

    def flush():
        if not cur:
            return
        text = "".join(ch for ch, _ in cur)
        if text.strip():
            boxes, sizes, weights = [], [], []
            for ch, i in cur:
                if ch.isspace():
                    continue
                try:
                    boxes.append(tp.get_charbox(i))
                except Exception:
                    pass
                sizes.append(raw.FPDFText_GetFontSize(tp.raw, i))
                weights.append(raw.FPDFText_GetFontWeight(tp.raw, i))
            if boxes:
                x0 = min(b[0] for b in boxes) - l_mb
                x1 = max(b[2] for b in boxes) - l_mb
                top = t_mb - max(b[3] for b in boxes)
                bottom = t_mb - min(b[1] for b in boxes)
            else:
                x0 = x1 = top = bottom = 0.0
            out.append({"text": text.rstrip(), "x0": round(x0, 1), "top": round(top, 1), "x1": round(x1, 1),
                        "bottom": round(bottom, 1), "size": round(statistics.median(sizes), 1) if sizes else 0.0,
                        "bold": (sum(1 for w in weights if w >= 600) / len(weights)) > 0.5 if weights else False})
        cur.clear()

    for i in range(n):
        u = raw.FPDFText_GetUnicode(tp.raw, i)
        ch = _PDFIUM_HYPHEN.get(u) or (chr(u) if u else "")
        if ch in ("\r", "\n"):
            flush()
            continue
        if ch:
            cur.append((ch, i))
    flush()
    for k, ln in enumerate(out):
        ln["idx"] = k
    return out


def _tables(plumb_page, tp, mb, H, cfg) -> list[dict]:
    l_mb, _b, _r, t_mb = mb
    out = []
    page_strict = None
    for t in plumb_page.find_tables():
        data = t.extract()
        if len(data) < 2 or max((len(r) for r in data), default=0) < 2:
            continue                                     # degenerate box, not a data table: text stays in flow
        if not any(v and str(v).strip() for r in data for v in r):
            continue                                     # ruled frame without any cell text: not a data table
        cells, agree, compared, corrected = [], 0, 0, 0
        for ri, row in enumerate(t.rows):
            for ci, cb in enumerate(row.cells):
                txt = data[ri][ci] if ci < len(data[ri]) else None
                rec = {"r": ri, "c": ci, "text": txt, "bbox": [round(v, 1) for v in cb] if cb else None,
                       "pdfium_text": None, "agrees": None}
                if cb and txt and txt.strip():
                    x0, top, x1, bottom = cb
                    other = _clean_pdfium(tp.get_text_bounded(left=x0 + l_mb, bottom=t_mb - bottom, right=x1 + l_mb,
                                                              top=t_mb - top))
                    rec["pdfium_text"] = other
                    a, b = _strict(txt), _strict(other)
                    if a != b and a and sorted(a) == sorted(b):
                        # same characters, different order: pdfplumber sorts characters by position inside the cell;
                        # pdfium keeps the content-stream (reading) order -> take pdfium's text, keep the original
                        rec["pdfplumber_text"] = txt
                        rec["correction"] = "reading_order_from_pdfium"
                        rec["text"] = txt = other.strip()
                        data[ri][ci] = txt
                        corrected += 1
                        # evidence: every line of the corrected cell occurs in the page's own text layer
                        if page_strict is None:
                            page_strict = _strict(_clean_pdfium(tp.get_text_range()))
                        rec["correction_in_page_text"] = all(_strict(ln) in page_strict
                                                             for ln in txt.split("\n") if ln.strip())
                        a = b if rec["correction_in_page_text"] else None
                    rec["agrees"] = a == b
                    compared += 1
                    agree += rec["agrees"]
                cells.append(rec)
        merged, expanded = _merged_cells(t.rows, data)
        ext = None
        ne0 = [str(v).strip() for v in expanded[0] if v is not None and str(v).strip()]
        if ne0 and any(_NUMERIC_CELL.fullmatch(v) for v in ne0):
            try:
                ext = _external_header(plumb_page, t, len(expanded[0]), cfg)
            except Exception:
                log.exception("external header failed")
        out.append({"bbox": [round(v, 1) for v in t.bbox], "rows": data, "rows_expanded": expanded, "merged": merged,
                    "cells": cells, "cells_compared": compared, "cells_agree": agree, "cells_corrected": corrected,
                    "external_header": ext})
    return out


def _external_header(plumb_page, t, ncol, cfg):
    """Column headings printed just above a ruled grid whose first row is already data.
    Words in a band above the table are assigned to columns by x-position; only word rows spreading over >= 2
    columns are used (a caption usually sits in one span). Returns {'cells': [...], 'top': y} or None."""
    x0, top, x1, _bottom = t.bbox
    band = plumb_page.crop((x0, max(0, top - cfg.ext_header_gap_pt), x1, max(top - 0.5, 0.1)), strict=False)
    words = band.extract_words()
    if not words:
        return None
    ref = max(t.rows, key=lambda r: sum(1 for c in r.cells if c))
    bounds = [(c[0], c[2]) if c else None for c in ref.cells]

    def col_of(w):
        xc = (w["x0"] + w["x1"]) / 2
        for ci, b in enumerate(bounds):
            if b and b[0] - 1 <= xc <= b[1] + 1:
                return ci
        return None

    rows_w = {}
    for w in words:
        rows_w.setdefault(round(w["top"] / 3), []).append(w)
    lines = sorted(rows_w.values(), key=lambda ws: -max(w["bottom"] for w in ws))[:2]   # the 2 rows nearest the grid
    lines = [ws for ws in lines if len({col_of(w) for w in ws if col_of(w) is not None}) >= 2]
    if not lines:
        return None
    cells = [[] for _ in range(ncol)]
    for ws in sorted(lines, key=lambda ws: min(w["top"] for w in ws)):
        for w in sorted(ws, key=lambda w: w["x0"]):
            ci = col_of(w)
            if ci is not None and ci < ncol:
                cells[ci].append(w["text"])
    header = [" ".join(c) for c in cells]
    filled = [h for h in header if h]
    if len(filled) < max(2, 0.5 * ncol) or sum(1 for h in filled if _NUMERIC_CELL.fullmatch(h)) > len(filled) / 2:
        return None
    return {"cells": header, "top": round(min(w["top"] for ws in lines for w in ws), 1)}


def _merged_cells(rows, data):
    """Resolve pdfplumber's None positions (parts of merged cells) to the owning cell via geometry.
    Returns (merged=[{r, c, owner:[r0, c0]}], rows_expanded) — expansion is derived and recorded."""
    nrow, ncol = len(data), max(len(r) for r in data)
    boxes = {(ri, ci): cb for ri, row in enumerate(rows) for ci, cb in enumerate(row.cells) if cb}
    col_x, row_y = {}, {}
    for c in range(ncol):                          # use the narrowest cell of the column (not a horizontal span)
        cand = [b for (r, cc), b in boxes.items() if cc == c]
        if cand:
            b = min(cand, key=lambda b: b[2] - b[0])
            col_x[c] = (b[0] + b[2]) / 2
    for r in range(nrow):
        cand = [b for (rr, c), b in boxes.items() if rr == r]
        if cand:
            b = min(cand, key=lambda b: b[3] - b[1])
            row_y[r] = (b[1] + b[3]) / 2
    expanded = [[data[r][c] if c < len(data[r]) else None for c in range(ncol)] for r in range(nrow)]
    merged = []
    for r in range(nrow):
        for c in range(ncol):
            if (r, c) in boxes or c not in col_x or r not in row_y:
                continue
            x, y = col_x[c], row_y[r]
            for (r0, c0), b in boxes.items():
                if b[0] - 0.5 <= x <= b[2] + 0.5 and b[1] - 0.5 <= y <= b[3] + 0.5:
                    merged.append({"r": r, "c": c, "owner": [r0, c0]})
                    expanded[r][c] = data[r0][c0] if c0 < len(data[r0]) else None
                    break
    return merged, expanded


def _images(page, raw, mb) -> tuple[list[dict], float, int, int, int]:
    l_mb, _b, _r, t_mb = mb
    W, H = page.get_size()
    area = max(W * H, 1.0)
    imgs, cov, n_path, n_txt = [], 0.0, 0, 0
    for k, obj in enumerate(page.get_objects(max_depth=4)):
        if obj.type == raw.FPDF_PAGEOBJ_IMAGE:
            try:
                l, b, r, t = obj.get_bounds()
                cov += max(0.0, r - l) * max(0.0, t - b) / area
                bbox = [round(l - l_mb, 1), round(t_mb - t, 1), round(r - l_mb, 1), round(t_mb - b, 1)]
            except Exception:
                bbox = None
            try:
                pw, ph = obj.get_px_size()
            except Exception:
                pw = ph = 0
            imgs.append({"obj_index": k, "bbox": bbox, "width": int(pw), "height": int(ph)})
        elif obj.type == raw.FPDF_PAGEOBJ_PATH:
            n_path += 1
        elif obj.type == raw.FPDF_PAGEOBJ_TEXT:
            n_txt += 1
    return imgs, min(cov, 1.0), n_path, n_txt, len(imgs)


def _raw_page(pdf, plumb, i, raw, cfg) -> dict:
    rp = {"page": i + 1, "page_index": i, "lines": [], "tables": [], "images": [], "text": "", "error": None}
    page = pdf[i]
    try:
        W, H = page.get_size()
        mb = page.get_mediabox()
        rp.update(width=round(W, 1), height=round(H, 1))
        try:
            rp["pdf_page_label"] = pdf.get_page_label(i) or None
        except Exception:
            rp["pdf_page_label"] = None
        failed = False
        tp = page.get_textpage()
        try:
            rp["text"] = tp.get_text_range() or ""
            rp["lines"] = _lines(tp, raw, mb)
        except Exception as e:
            failed = True
            rp["error"] = type(e).__name__
            log.exception("text failed p%d", i + 1)
        imgs, cov, n_path, n_txt, n_img = _images(page, raw, mb)
        rp["images"] = imgs
        rp["n_paths"], rp["n_images"] = n_path, n_img
        nonws = sum(1 for c in rp["text"] if not c.isspace())
        rp["chars"] = nonws
        rp["page_class"] = _classify(nonws, _bad_ratio(rp["text"]), cov, n_img, n_path, n_txt, failed)
        rp["image_coverage"] = round(cov, 3)
        if rp["page_class"] in ("text", "fullpage_image_with_text_layer", "graphics_low_text", "near_blank") and nonws:
            try:
                rp["tables"] = _tables(plumb.pages[i], tp, mb, H, cfg)
            except Exception as e:
                rp["table_error"] = type(e).__name__
                log.exception("tables failed p%d", i + 1)
        tp.close()
    except Exception as e:
        rp["page_class"] = "page_load_failed"
        rp["error"] = type(e).__name__
        log.exception("page failed p%d", i + 1)
    finally:
        page.close()
    return rp


# ============================================================================ phase 2: structure, markdown, chunks
def _assign_table_lines(rp, cfg):
    """Mark lines inside a table (or its caption/footnotes) as consumed; returns {table_idx: {caption, footnotes, first_idx}}."""
    info = {}
    lines = rp["lines"]
    for ti, t in enumerate(rp["tables"]):
        x0, top, x1, bottom = t["bbox"]
        if t.get("external_header"):
            top = t["external_header"]["top"]                 # header band above the grid belongs to the table
        inside = [ln for ln in lines if "table" not in ln and x0 - 1 <= (ln["x0"] + ln["x1"]) / 2 <= x1 + 1
                  and top - 1 <= (ln["top"] + ln["bottom"]) / 2 <= bottom + 1]
        # A line is represented by the table only if EVERY word of it is a word of the table's cells (whole-word
        # multiset budget). Otherwise it stays in the text flow, so text the cell grid misses (an article number no
        # cell contains, text beside the table) is never lost; at worst a line appears both as text and in the table.
        ext_cells = t["external_header"]["cells"] if t.get("external_header") else []
        budget = Counter(x for v in [v for r in t["rows"] for v in r if v] + list(ext_cells)
                         for x in (_alnum(w) for w in re.findall(r"\w+", str(v))) if x)
        kept_inside = []
        for ln in sorted(inside, key=lambda l: l["idx"]):
            need = Counter(x for x in (_alnum(w) for w in re.findall(r"\w+", ln["text"])) if x)
            if all(budget[k] >= v for k, v in need.items()):
                budget.subtract(need)
                ln["table"] = ti
                kept_inside.append(ln)
            else:
                ln["table_overlap"] = ti
        inside = kept_inside
        above = [ln for ln in lines if "table" not in ln and 0 <= top - ln["bottom"] <= cfg.caption_gap_pt
                 and ln["x1"] > x0 and ln["x0"] < x1 and len(ln["text"]) <= 160]
        caption = max(above, key=lambda l: l["bottom"]) if above else None
        if caption:
            caption["table"] = ti
        below = sorted([ln for ln in lines if "table" not in ln and 0 <= ln["top"] - bottom <= cfg.footnote_gap_pt
                        and FOOTNOTE_RE.match(ln["text"])], key=lambda l: l["top"])
        foot = []
        last = bottom
        for ln in below:
            if ln["top"] - last <= cfg.footnote_gap_pt:
                ln["table"] = ti
                foot.append(ln)
                last = ln["bottom"]
        idxs = [ln["idx"] for ln in inside + ([caption] if caption else []) + foot]
        info[ti] = {"caption": caption, "footnotes": foot, "first_idx": min(idxs) if idxs else None}
    return info


_NUMERIC_CELL = re.compile(r"[\d\s.,\-+/–±≤≥<>~xX×%]+")


def _header_depth(rows) -> int:
    """Number of leading header rows (0–3): rows whose non-empty cells are all non-numeric, provided a later
    row contains a numeric cell. Empty/merged cells (None or '') are ignored. Heuristic; reviewed manually."""
    def textual(r):
        ne = [str(v).strip() for v in r if v is not None and str(v).strip()]
        return bool(ne) and all(not _NUMERIC_CELL.fullmatch(v) for v in ne)
    depth = 0
    for r in rows[:3]:
        if textual(r):
            depth += 1
        else:
            break
    later_numeric = any(v is not None and str(v).strip() and _NUMERIC_CELL.fullmatch(str(v).strip())
                        for r in rows[depth:] for v in r)
    return depth if depth and depth < len(rows) and later_numeric else 0


def _table_markdown(t, caption, footnotes) -> tuple[str, str, list[str], list[str], int, int, str]:
    """Return (full_md, header_md, body_row_mds, footnote_lines, header_rows, data_start, header_source).
    The first header row is the Markdown header line; further header rows follow it; all are repeated with every
    split part. With an external header (above the grid) every grid row is data (data_start = 0)."""
    rows = t.get("rows_expanded") or t["rows"]                 # merged cells repeated so every row is self-contained
    ncol = max(len(r) for r in rows)
    norm = [[_md_cell(r[c]) if c < len(r) else "" for c in range(ncol)] for r in rows]
    ext = t.get("external_header")
    if ext:
        header_rows, data_start, source = 1, 0, "above_table_text"
        head = "| " + " | ".join(_md_cell(v) for v in ext["cells"]) + " |\n|" + "---|" * ncol
    else:
        header_rows = _header_depth(rows)
        data_start = max(header_rows, 1)
        source = "grid_rows" if header_rows else "not_detected"
        head = "| " + " | ".join(norm[0]) + " |\n|" + "---|" * ncol
        if data_start > 1:
            head += "\n" + "\n".join("| " + " | ".join(r) + " |" for r in norm[1:data_start])
    body = ["| " + " | ".join(r) + " |" for r in norm[data_start:]]
    cap = f"**{caption['text'].strip()}**" if caption else None
    foot = [ln["text"].strip() for ln in footnotes]
    header_md = ((cap + "\n\n") if cap else "") + head
    full = header_md + ("\n" + "\n".join(body) if body else "") + ("\n\n" + "\n".join(foot) if foot else "")
    return full, header_md, body, foot, header_rows, data_start, source


def build_elements(rp, body_size, heading_levels, cfg):
    """Ordered page elements: headings, paragraphs, tables."""
    tinfo = _assign_table_lines(rp, cfg)
    elements, emitted = [], set()
    para, prev = [], None

    def flush_para():
        nonlocal para
        if para:
            elements.append({"kind": "para", "md": "\n".join(para)})
        para = []

    for ln in rp["lines"]:
        if "table" in ln:
            ti = ln["table"]
            if ti not in emitted:
                flush_para()
                elements.append({"kind": "table", "ti": ti})
                emitted.add(ti)
            prev = None
            continue
        text = ln["text"].strip()
        is_heading = (body_size and ln["size"] >= cfg.heading_size_ratio * body_size and len(text) <= 150
                      and sum(c.isalpha() for c in text) >= 2 and not PRINTED_RE.match(text))
        if is_heading:
            flush_para()
            level = heading_levels.get(ln["size"], 3)
            if elements and elements[-1]["kind"] == "heading" and elements[-1]["level"] == level and prev is not None \
                    and ln["top"] - prev["bottom"] < 1.2 * (ln["bottom"] - ln["top"] + 1):
                elements[-1]["text"] += " " + text
                elements[-1]["md"] = "#" * level + " " + elements[-1]["text"]
            else:
                elements.append({"kind": "heading", "level": level, "text": text, "md": "#" * level + " " + text})
            prev = ln
            continue
        if prev is not None and para:
            h = max(prev["bottom"] - prev["top"], ln["bottom"] - ln["top"], 1.0)
            gap = ln["top"] - prev["bottom"]
            if gap > 1.5 * h or ln["top"] < prev["top"] - 5 or BULLET_RE.match(ln["text"]):
                flush_para()
        m = BULLET_RE.match(ln["text"])
        para.append("- " + ln["text"][m.end():].strip() if m else _md_escape_line(text))
        prev = ln
    flush_para()
    # tables that consumed no text line (rare): appended at the end of the page
    for ti, t in enumerate(rp["tables"]):
        if ti not in emitted:
            elements.append({"kind": "table", "ti": ti})
    for el in elements:
        if el["kind"] == "table":
            t = rp["tables"][el["ti"]]
            inf = tinfo[el["ti"]]
            (el["full"], el["header_md"], el["body"], el["foot"], el["header_rows"], el["data_start"],
             el["header_source"]) = _table_markdown(t, inf["caption"], inf["footnotes"])
            el["md"] = el["full"]
            el["caption"] = inf["caption"]["text"].strip() if inf["caption"] else None
    return elements


def _split_long(md: str, tok, max_tokens: int) -> list[str]:
    if tok(md) <= max_tokens:
        return [md]
    pieces, cur = [], ""
    for unit in re.split(r"(?<=[.!?;:])\s+|\n", md):
        if not unit:
            continue
        cand = (cur + " " + unit).strip() if cur else unit
        if cur and tok(cand) > max_tokens:
            pieces.append(cur)
            cur = unit
        else:
            cur = cand
        while tok(cur) > max_tokens:                      # a single unit longer than max: hard split by words
            words = cur.split()
            if len(words) == 1 or tok(words[0]) > max_tokens:     # one very long word (no spaces): split by characters
                n = max(1, max_tokens * 4 - 4)
                head, cur = (words[0][:n], words[0][n:] + (" " + " ".join(words[1:]) if len(words) > 1 else ""))
                pieces.append(head)
                continue
            k = max(1, int(len(words) * max_tokens / max(tok(cur), 1)))
            while k > 1 and tok(" ".join(words[:k])) > max_tokens:
                k -= 1
            pieces.append(" ".join(words[:k]))
            cur = " ".join(words[k:])
    if cur:
        pieces.append(cur)
    return pieces


# ============================================================================ document
def extract_document(path: str, *, sha256: str, file_paths: list[str], category: str, owner_shard: str,
                     cfg: EngineConfig | None = None) -> dict:
    import pdfplumber
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    cfg = cfg or EngineConfig()
    tok = cfg.chunk.tokenizer
    t0 = time.perf_counter()
    did = make_doc_id(sha256)
    file_path = sorted(file_paths)[0]
    res = {"manifest": [], "pages": [], "chunks": [], "tables": [], "images": [], "issues": [], "markdown": ""}

    def issue(code, severity, page=None, record_ids=(), detail="", fallback="none"):
        iid = "e_" + short_hash(did, code, page, detail, *record_ids, len(res["issues"]))
        res["issues"].append({"schema_version": SCHEMA_VERSION, "record_type": "issue", "issue_id": iid, "code": code,
                              "severity": severity, "doc_id": did, "page": page, "record_ids": list(record_ids),
                              "detail": detail, "fallback": fallback, "resolved": False})
        return iid

    try:
        pdf = pdfium.PdfDocument(path)
    except Exception as e:
        issue("DOC_OPEN_FAILED", "error", detail=type(e).__name__, fallback="manual")
        res["manifest"].append({"schema_version": SCHEMA_VERSION, "record_type": "document", "doc_id": did,
                                "sha256": sha256, "file_path": file_path, "file_paths": sorted(file_paths),
                                "category": category, "owner_shard": owner_shard, "pages": None,
                                "verification_status": "failed"})
        res["markdown"] = f"---\ndoc_id: {did}\nverification_status: failed\n---\n"
        return res

    try:
        n = len(pdf)
        try:
            md_meta = {k: v for k, v in pdf.get_metadata_dict().items() if k in ("Title", "Producer", "Creator", "CreationDate", "ModDate")}
        except Exception:
            md_meta = {}
        with pdfplumber.open(path) as plumb:
            raws = []
            for i in range(n):
                raws.append(_raw_page(pdf, plumb, i, raw, cfg))
                try:
                    plumb.pages[i].close()
                except Exception:
                    pass
    finally:
        pdf.close()

    # ---------------- doc-level statistics
    size_w = Counter()
    for rp in raws:
        if rp.get("page_class") == "text":
            for ln in rp["lines"]:
                size_w[ln["size"]] += len(ln["text"])
    body = size_w.most_common(1)[0][0] if size_w else 0.0
    hsizes = sorted({ln["size"] for rp in raws for ln in rp["lines"] if body and ln["size"] >= cfg.heading_size_ratio * body}, reverse=True)
    heading_levels = {s: min(k + 1, 3) for k, s in enumerate(hsizes)}
    page_lang = {rp["page"]: _lang(rp["text"], cfg.lang_min_chars) for rp in raws}
    langs = Counter(l for l in page_lang.values() if l != "UNKNOWN")
    doc_lang = langs.most_common(1)[0][0] if langs else "UNKNOWN"

    # printed page numbers (candidate only; 'verified' requires a rendered spot-check by a human)
    text_pages = [rp for rp in raws if rp.get("page_class") == "text"]
    found = {}
    for rp in text_pages:
        H = rp.get("height", 0) or 1
        for ln in rp["lines"]:
            if (ln["top"] < 0.08 * H or ln["bottom"] > 0.92 * H):
                m = PRINTED_RE.match(ln["text"].strip())
                if m:
                    found[rp["page"]] = int(m.group(1))
                    break
    offs = Counter(v - p for p, v in found.items())
    printed = {}
    if offs and text_pages:
        off, cnt = offs.most_common(1)[0]
        if cnt / len(text_pages) >= cfg.printed_page_share:
            printed = {p: str(v) for p, v in found.items() if v - p == off}

    # title / type / date / version
    first = next((rp for rp in raws if rp.get("lines")), None)
    title, title_src = None, None
    if first:
        cand = [ln for ln in first["lines"] if sum(c.isalpha() for c in ln["text"]) >= 3]
        if cand:
            mx = max(ln["size"] for ln in cand)
            top_lines = [ln["text"].strip() for ln in cand if ln["size"] == mx][:3]
            title, title_src = " ".join(top_lines), "first_page_largest_text"
    if not title and md_meta.get("Title") and not re.search(r"\.(indd|docx?|pdf|xlsx?)$|^microsoft", md_meta["Title"], re.I):
        title, title_src = md_meta["Title"].strip(), "pdf_metadata_title"
    if not title:
        title, title_src = Path(file_path).stem, "file_name"
        issue("DOC_TITLE_FALLBACK", "warning", detail="title taken from file name")
    first_text = "\n".join(rp["text"] for rp in raws[:2])
    if category in CATEGORY_DOC_TYPES:                    # team-corrected category mapping takes precedence
        doc_type, dt_rule = CATEGORY_DOC_TYPES[category], "category_default"
    else:
        doc_type, dt_rule = classify_doc_type(Path(file_path).name, first_text, str(Path(file_path).parent),
                                              title if title_src != "file_name" else "")
    edge_lines = [(rp["page"], ln["text"]) for rp in (raws[:1] + raws[-1:]) for ln in rp.get("lines", [])]
    dinfo = find_doc_date(edge_lines, doc_lang)
    vinfo = find_doc_version(edge_lines, Path(file_path).name)

    # useful embedded images (repeated logos filtered)
    sig = Counter()
    for rp in raws:
        for im in rp["images"]:
            sig[(im["width"], im["height"], tuple(round(v) for v in im["bbox"]) if im["bbox"] else None)] += 1

    md = ["---", f"schema_version: \"{SCHEMA_VERSION}\"", f"doc_id: {did}", f"doc_title: {json.dumps(title, ensure_ascii=False)}",
          f"doc_type: {doc_type}", f"languages: {json.dumps(sorted(langs, key=lambda k: -langs[k]))}",
          f"version: {json.dumps(vinfo['version'], ensure_ascii=False)}", f"date: {json.dumps(dinfo['date'])}",
          f"file_path: {json.dumps(file_path, ensure_ascii=False)}", f"file_paths: {json.dumps(sorted(file_paths), ensure_ascii=False)}",
          f"category: {category}", f"pages: {n}", f"extractor: \"{ENGINE_VERSION}\"", "---", ""]
    section_path: list[str] = []
    doc_unverified = False
    cov_list = []

    for rp in raws:
        p = rp["page"]
        pid = make_page_id(did, p)
        pclass = rp.get("page_class", "page_load_failed")
        prec = {"schema_version": SCHEMA_VERSION, "record_type": "page", "page_id": pid, "doc_id": did, "page": p,
                "page_index": rp["page_index"], "pdf_page_label": rp.get("pdf_page_label"),
                "printed_page": printed.get(p), "printed_page_status": "candidate" if p in printed else None,
                "page_class": pclass, "language": page_lang.get(p, "UNKNOWN"), "n_chars": rp.get("chars", 0),
                "n_images": rp.get("n_images", 0), "n_paths": rp.get("n_paths", 0),
                "image_coverage": rp.get("image_coverage", 0),
                "text_sha1": short_hash(rp["text"]), "chunk_ids": [], "table_ids": [], "image_ids": [], "ocr": False,
                "render_path": None, "status": "ok", "warnings": []}
        label = f" | label: {prec['pdf_page_label']}" if prec["pdf_page_label"] else ""
        pr = f" | printed {prec['printed_page']} (candidate)" if prec["printed_page"] else ""
        md.append(f"<!-- page {p}{label}{pr} | id {pid} | class {pclass} | status {{STATUS}} -->")
        page_md_start = len(md)

        if pclass in FAILED_CLASSES:
            prec["status"] = "failed"
            iid = issue({"scanned_image_no_text": "PAGE_NO_TEXT_LAYER", "text_garbled": "PAGE_TEXT_GARBLED",
                         "text_extraction_failed": "PAGE_TEXT_FAILED", "page_load_failed": "PAGE_LOAD_FAILED"}[pclass],
                        "error", page=p, record_ids=[pid], detail=f"class {pclass}, {rp.get('chars', 0)} chars",
                        fallback=FAILED_CLASSES[pclass])
            prec["warnings"].append(iid)
            md.append(f"> **[Page {p}: no usable text layer — pending {FAILED_CLASSES[pclass].upper()} fallback (issue {iid})]**")
            doc_unverified = True
        elif pclass == "blank" or (pclass == "near_blank" and not rp.get("chars")):
            prec["status"] = "blank"
            md.append(f"> [Page {p}: blank]")
        else:
            page_unverified = False
            if pclass == "fullpage_image_with_text_layer":
                prec["warnings"].append(issue("IMAGE_BACKED_TEXT_LAYER", "warning", page=p, record_ids=[pid],
                                              detail="text layer over full-page image; quality unknown", fallback="render_review"))
                page_unverified = True
            if pclass == "graphics_low_text":
                prec["warnings"].append(issue("GRAPHICS_LOW_TEXT", "warning", page=p, record_ids=[pid],
                                              detail="drawing/graphics page with little text", fallback="render_review"))
            elif rp.get("chars", 0) < cfg.sparse_text_chars and (rp.get("image_coverage", 0) >= 0.25
                                                                  or rp.get("n_paths", 0) >= cfg.sparse_text_paths):
                # little text but substantial graphics: content probably drawn as paths/images -> not fully extracted
                prec["status"] = "partial"
                prec["warnings"].append(issue("PAGE_TEXT_SPARSE", "error", page=p, record_ids=[pid],
                                              detail=f"{rp.get('chars', 0)} chars, {rp.get('n_paths', 0)} paths, "
                                                     f"image coverage {rp.get('image_coverage', 0)}", fallback="ocr"))
                doc_unverified = True
            if rp.get("table_error"):
                prec["warnings"].append(issue("TABLE_DETECTION_FAILED", "warning", page=p, record_ids=[pid],
                                              detail=rp["table_error"], fallback="render_review"))
                prec["status"] = "partial"
            elements = build_elements(rp, body, heading_levels, cfg)

            # tables (walk elements in order to know the section heading in force for each table)
            local_sp = list(section_path)
            k = 0
            for el in elements:
                if el["kind"] == "heading":
                    del local_sp[el["level"] - 1:]
                    local_sp.append(el["text"])
                    continue
                if el["kind"] != "table":
                    continue
                k += 1
                t = rp["tables"][el["ti"]]
                tid = f"{pid}:t{k:02d}"
                el["table_id"] = tid
                cells_ok = t["cells_compared"] > 0 and t["cells_agree"] == t["cells_compared"]
                header_ok = bool(el["header_rows"])
                ok = cells_ok and header_ok and not page_unverified
                rows_x = t["rows_expanded"]
                ncol = max(len(r) for r in rows_x)
                hn = el["data_start"]
                hdr_rows = ([t["external_header"]["cells"]] if t.get("external_header") else []) + rows_x[:hn]
                columns = []
                for c in range(ncol):
                    path = []
                    for r in hdr_rows:
                        v = _md_cell(r[c]) if c < len(r) else ""
                        if v and (not path or path[-1] != v):
                            path.append(v)
                    hraw = " › ".join(path)
                    u_raw, u_norm = header_unit(hraw)
                    columns.append({"col": c, "header_path": path, "header_raw": hraw or None,
                                    "unit_raw": u_raw, "unit": u_norm, "unit_source": "column_header" if u_raw else None})
                id_cols = [c for c in range(ncol) if el["header_rows"] and
                           is_identifier_column(columns[c]["header_raw"] or "",
                                                [r[c] if c < len(r) and r[c] else "" for r in rows_x[hn:]])]
                el["id_values"] = [[(r[c] or "").strip() for c in id_cols if c < len(r)] for r in rows_x[hn:]]
                role, role_rule = table_role(el["caption"], " ".join(col["header_raw"] or "" for col in columns),
                                             local_sp[-1] if local_sp else None, doc_type, bool(id_cols))
                el["row_role"] = role
                el["columns"] = columns
                el["data_rows"] = [[_md_cell(r[c]) if c < len(r) else "" for c in range(ncol)] for r in rows_x[hn:]]
                trec = {"schema_version": SCHEMA_VERSION, "record_type": "table", "table_id": tid, "doc_id": did,
                        "page_id": pid, "page": p, "bbox": t["bbox"], "caption": el["caption"],
                        "caption_provenance": "extracted" if el["caption"] else None, "n_rows": len(t["rows"]), "n_cols": ncol,
                        "header_rows": el["header_rows"], "header_source": el["header_source"], "data_start_row": hn,
                        "external_header": t["external_header"]["cells"] if t.get("external_header") else None,
                        "subject_axis": "rows", "identifier_columns": id_cols, "columns": columns,
                        "table_role": role, "table_role_rule": role_rule, "row_role_provenance": "derived",
                        "row_roles": [role] * (len(rows_x) - hn),
                        "cells": [{k2: v for k2, v in c.items() if k2 != "pdfium_text"} for c in t["cells"]],
                        "rows": t["rows"], "rows_expanded": rows_x, "merged_cells": t["merged"], "markdown": el["full"],
                        "footnotes": el["foot"], "method": "pdfplumber.lines",
                        "verification": {"method": "strict_symbols_v2", "cell_text": "verified" if cells_ok else "unverified",
                                         "structure": "header_detected" if header_ok else "header_not_detected",
                                         "semantics": "not_checked",
                                         "cells_corrected_reading_order": t.get("cells_corrected", 0),
                                         "cells_compared_with_pdfium": t["cells_compared"], "cells_agree": t["cells_agree"],
                                         "empty_or_merged_cells": sum(1 for c in t["cells"] if not (c["text"] or "").strip())},
                        "provenance": "extracted", "verification_status": "verified" if ok else "unverified", "warnings": []}
                if t.get("cells_corrected"):
                    trec["warnings"].append(issue("TABLE_CELL_READING_ORDER_CORRECTED", "info", page=p, record_ids=[tid],
                                                  detail=f"{t['cells_corrected']} cells: pdfium reading order used",
                                                  fallback="none"))
                if not cells_ok:
                    trec["warnings"].append(issue("TABLE_CELL_MISMATCH" if t["cells_compared"] else "TABLE_NOT_CHECKABLE",
                                                  "warning", page=p, record_ids=[tid],
                                                  detail=f"{t['cells_compared'] - t['cells_agree']} of {t['cells_compared']} cells disagree",
                                                  fallback="render_review"))
                    doc_unverified = True
                if not el["header_rows"]:
                    trec["warnings"].append(issue("TABLE_HEADER_NOT_DETECTED", "warning", page=p, record_ids=[tid],
                                                  detail="first row rendered as header line only", fallback="render_review"))
                if t["merged"]:
                    trec["warnings"].append(issue("MERGED_CELL_EXPANDED", "info", page=p, record_ids=[tid],
                                                  detail=f"{len(t['merged'])} merged positions repeated from owner cell",
                                                  fallback="none"))
                res["tables"].append(trec)
                prec["table_ids"].append(tid)
                el["status"] = trec["verification_status"]
            # page markdown in reading order (same element strings the chunks are built from)
            for el in elements:
                if el["kind"] == "table":
                    md.append(f"<!-- table {el['table_id']} | status {el['status']} | method pdfplumber.lines -->")
                md.append(el["md"])

            # chunks
            chunks = _page_chunks(elements, section_path, cfg, tok)
            # token coverage: every word of the page text layer must occur contiguously in some chunk
            # (a character-count measure cannot see a lost number whose digits occur elsewhere on the page)
            src_toks = [x for x in (_alnum(w) for w in re.findall(r"\w+", rp["text"])) if x]
            got_toks = [_alnum(w) for c in chunks for w in re.findall(r"\w+", c["text"])]
            got_set = set(got_toks)
            got_txt = "".join(got_toks)        # same characters in the same order, word boundaries may differ (hyphenation)
            total = sum(len(x) for x in src_toks)
            coverage = (sum(len(x) for x in src_toks if x in got_set or x in got_txt) / total) if total else 1.0
            cov_list.append(coverage)
            prec["text_coverage"] = round(coverage, 4)
            if coverage < cfg.coverage_ok:
                prec["warnings"].append(issue("COVERAGE_LOW", "warning", page=p, record_ids=[pid],
                                              detail=f"alphanumeric coverage {coverage:.4f}", fallback="render_review"))
                page_unverified = True
                doc_unverified = True
            for k, c in enumerate(chunks, 1):
                cid = f"{pid}:c{k:02d}"
                prods, cands = find_products(c["text"], c.get("id_values"))
                status = c.get("status") or ("unverified" if page_unverified else "verified")
                if page_unverified:
                    status = "unverified"
                # tables: detection on cell fragments is unreliable -> page language
                lang, lang_src = (_lang(c["text"], cfg.lang_min_chars), "chunk") if c["content_type"] == "text" else ("UNKNOWN", None)
                if lang == "UNKNOWN" and prec["language"] != "UNKNOWN":
                    lang, lang_src = prec["language"], "page"
                if lang == "UNKNOWN" and len(langs) == 1:          # single-language document only
                    lang, lang_src = next(iter(langs)), "document"
                if lang == "UNKNOWN":
                    lang_src = None
                sp = c["section_path"]
                rec = {
                    "doc_id": did, "doc_title": title, "doc_type": doc_type, "language": lang,
                    "version": vinfo["version"], "date": dinfo["date"], "file_path": file_path, "page": p,
                    "section": sp[-1] if sp else None, "products": prods, "text": c["text"],
                    "chunk_id": cid, "content_type": c["content_type"], "language_source": lang_src,
                    "embed_text": " › ".join([title] + sp) + f" | p. {p}\n" + c["text"],
                    "section_path": sp, "locator": {"kind": "pdf_page", "page": p, "bbox": c.get("bbox")},
                    "pdf_page_label": prec["pdf_page_label"], "printed_page": prec["printed_page"],
                    "printed_page_status": prec["printed_page_status"], "file_paths": sorted(file_paths),
                    "doc_title_source": title_src, "doc_type_rule": dt_rule,
                    "version_source": vinfo["version_source"], "date_raw": dinfo["date_raw"],
                    "date_precision": dinfo["date_precision"], "date_source": dinfo["date_source"],
                    "product_keys": [product_key(x) for x in prods], "products_provenance": "derived",
                    "product_candidates": cands, "table_ids": c.get("table_ids", []), "image_ids": [], "fact_ids": [],
                    "row_role": c.get("row_role"),
                    "part": c.get("part"), "table_format": c.get("table_format"),
                    "tokens": tok(c["text"]), "overlap_tokens": c.get("overlap", 0),
                    "ocr": False, "provenance": "extracted", "verification_status": status, "warnings": [],
                    "schema_version": SCHEMA_VERSION, "record_type": "chunk"}
                assert list(rec)[:11] == NITISH_KEYS
                res["chunks"].append(rec)
                prec["chunk_ids"].append(cid)
            # section path carries over to next page
        # images (useful only)
        n_pages = max(n, 1)
        for k, im in enumerate(rp["images"], 1):
            key = (im["width"], im["height"], tuple(round(v) for v in im["bbox"]) if im["bbox"] else None)
            repeated = n_pages >= 3 and sig[key] / n_pages > cfg.repeated_image_page_share
            if im["width"] >= cfg.useful_image_min_px and im["height"] >= cfg.useful_image_min_px \
                    and im["width"] * im["height"] >= cfg.useful_image_min_pixels and not repeated:
                iid = f"{pid}:i{k:02d}"
                res["images"].append({"schema_version": SCHEMA_VERSION, "record_type": "image", "image_id": iid,
                                      "origin": "pdf_embedded", "doc_id": did, "page": p, "bbox": im["bbox"],
                                      "object_index": im["obj_index"], "width": im["width"], "height": im["height"],
                                      "sha256": None, "asset_path": None, "file_paths": sorted(file_paths),
                                      "provenance": "extracted", "verification_status": "verified", "warnings": []})
                prec["image_ids"].append(iid)
                md.append(f"<!-- image {iid} | {im['width']}x{im['height']} | asset pending (image workstream) -->")
        md[page_md_start - 1] = md[page_md_start - 1].replace("{STATUS}", prec["status"])
        md.append("")
        res["pages"].append(prec)

    n_failed = sum(1 for pr in res["pages"] if pr["status"] == "failed")
    res["manifest"].append({
        "schema_version": SCHEMA_VERSION, "record_type": "document", "doc_id": did, "sha256": sha256,
        "file_path": file_path, "file_paths": sorted(file_paths), "category": category, "owner_shard": owner_shard,
        "doc_title": title, "doc_title_source": title_src, "doc_type": doc_type, "doc_type_provenance": "derived",
        "doc_type_rule": dt_rule, "profile": None, "languages": sorted(langs, key=lambda k: -langs[k]),
        **vinfo, **dinfo, "pdf_metadata": md_meta, "pages": n,
        "coverage": {s: sum(1 for pr in res["pages"] if pr["status"] == s) for s in ("ok", "partial", "failed", "blank")},
        "text_coverage_min": round(min(cov_list), 4) if cov_list else None,
        "printed_pages": {"candidate_pages": len(printed), "status": "candidate" if printed else None},
        "tiers_completed": [0], "extractor": {"engine": ENGINE_VERSION},
        "verification_status": "unverified" if (doc_unverified or n_failed) else "verified",
        "seconds": round(time.perf_counter() - t0, 3)})
    res["markdown"] = "\n".join(md).rstrip() + "\n"
    return res


def _table_chunks(el, tok, max_tokens) -> list[dict]:
    """Split one table into chunks <= max_tokens without dropping anything.
    Row mode: caption + header repeated, whole rows, footnotes (conditions) attached when they fit.
    Record mode (row or header too large): one row as 'header [unit]: value' lines, prefixed with the caption and
    the row's subject (identifier columns or first cell); long values continue in further parts ('(cont.)').
    Footnotes that do not fit are emitted as their own chunk(s) with the caption + header."""
    budget = max_tokens - 4
    cap = f"**{el['caption']}**" if el.get("caption") else ""
    foot_txt = "\n".join(el["foot"])
    header_md = el["header_md"]
    out = []
    attach_foot = bool(foot_txt) and tok(foot_txt) <= budget // 4
    foot = ("\n\n" + foot_txt) if attach_foot else ""
    if foot_txt and not attach_foot:
        head = header_md if tok(header_md) <= budget // 3 else cap
        for piece in _split_long(foot_txt, tok, budget - tok(head) - 4):
            out.append({"text": (head + "\n\n" if head else "") + piece, "table_format": "conditions", "id_values": []})
    ids = el.get("id_values") or []
    rows = el.get("data_rows") or []
    if tok(el["full"]) <= budget and (attach_foot or not foot_txt):
        out.insert(0, {"text": el["full"], "table_format": "rows", "id_values": [v for r in ids for v in r]})
        return _number(out)
    row_mode = bool(el["body"]) and tok(header_md + foot) <= budget // 2
    grp = []

    def emit_rows():
        if grp:
            out.append({"text": header_md + "\n" + "\n".join(el["body"][j] for j in grp) + foot, "table_format": "rows",
                        "id_values": [v for j in grp for v in (ids[j] if j < len(ids) else [])]})
            grp.clear()

    labels = [" › ".join(col["header_path"]) if col.get("header_path") else f"Column {col['col'] + 1}"
              for col in el.get("columns") or []]
    for ri, row_md in enumerate(el["body"]):
        if row_mode and tok(header_md + "\n" + row_md + foot) <= budget:
            if grp and tok(header_md + "\n" + "\n".join(el["body"][j] for j in grp + [ri]) + foot) > budget:
                emit_rows()
            grp.append(ri)
            continue
        emit_rows()
        out.extend(_record_chunks(rows[ri] if ri < len(rows) else [], labels, ids[ri] if ri < len(ids) else [],
                                  ri, cap, foot, tok, budget))
    emit_rows()
    if not el["body"]:                                   # header-only table that is too large
        for piece in _split_long(header_md, tok, budget):
            out.append({"text": piece, "table_format": "conditions", "id_values": []})
    return _number(out)


def _record_chunks(cells, labels, id_vals, ri, cap, foot, tok, budget) -> list[dict]:
    subject = " / ".join(v for v in id_vals if v) or next((v for v in cells if v), "")
    head = (cap + "\n" if cap else "") + f"Table row {ri + 1}" + (f" — {subject[:120]}" if subject else "")
    room = budget - tok(head) - tok(foot) - 12
    lines = []
    for c, v in enumerate(cells):
        if not v:
            continue
        lab = labels[c] if c < len(labels) else f"Column {c + 1}"
        line = f"- {lab}: {v}"
        if tok(line) <= room:
            lines.append(line)
        else:                                            # a very long cell or label: continue it, never truncate
            lab_s = lab if tok(lab) <= room // 4 else lab[: room]          # label repeated in full on the first piece
            for k, piece in enumerate(_split_long(v, tok, max(room - tok(lab_s) - 8, 16))):
                lines.append(f"- {lab if k == 0 and tok(lab) <= room // 2 else lab_s}{' (cont.)' if k else ''}: {piece}")
    parts, cur = [], []
    for ln in lines:
        if cur and tok(head + "\n" + "\n".join(cur + [ln]) + foot) > budget:
            parts.append(cur)
            cur = []
        cur.append(ln)
    if cur:
        parts.append(cur)
    return [{"text": head + (f" (part {k}/{len(parts)})" if len(parts) > 1 else "") + "\n" + "\n".join(p) + foot,
             "table_format": "record", "id_values": [v for v in id_vals if v]} for k, p in enumerate(parts, 1)]


def _number(parts: list[dict]) -> list[dict]:
    for k, p in enumerate(parts, 1):
        p["part"] = {"index": k, "of": len(parts)}
    return parts


def _page_chunks(elements, section_path, cfg, tok) -> list[dict]:
    """Page-bounded chunks. Text: 512–768 tokens target, ~80-token overlap on size splits. Tables: own chunks,
    split by whole rows with caption + header repeated and footnotes (conditions) attached to every part."""
    cc = cfg.chunk
    out, cur, cur_tok, cur_sp, overlap = [], [], 0, None, ""

    def flush(reason):
        nonlocal cur, cur_tok, cur_sp, overlap
        if not cur or (overlap and len(cur) == 1 and cur[0] == overlap):
            cur, cur_tok, overlap = [], 0, ""            # nothing new since the overlap: emit nothing
            return
        text = "\n\n".join(cur)
        out.append({"text": text, "content_type": "text", "section_path": list(cur_sp or []),
                    "overlap": tok(overlap) if overlap else 0})
        overlap = ""
        if reason == "size":
            words = text.split()
            take = []
            while words and tok(" ".join(take)) < cc.overlap_tokens:
                take.insert(0, words.pop())
            overlap = " ".join(take)
        cur, cur_tok, cur_sp = ([overlap] if overlap else []), (tok(overlap) if overlap else 0), list(section_path)

    for el in elements:
        if el["kind"] == "heading" and tok(el["md"]) > 150:
            el = {"kind": "para", "md": el["md"]}
        if el["kind"] == "heading":
            if cur_tok >= cc.heading_break_min_tokens or (cur and cur_tok + tok(el["md"]) > cc.max_tokens):
                flush("heading")
                cur, cur_tok, overlap = [], 0, ""
            del section_path[el["level"] - 1:]
            section_path.append(el["text"])
            if not cur or (overlap and len(cur) == 1):
                cur_sp = list(section_path)
            cur.append(el["md"])
            cur_tok += tok(el["md"])
            continue
        if el["kind"] == "para":
            if cur_sp is None:
                cur_sp = list(section_path)
            # pieces leave room for the overlap prefix so that overlap + piece <= max_tokens
            for piece in _split_long(el["md"], tok, max(cc.max_tokens - cc.overlap_tokens - 4, 32)):
                t = tok(piece)
                if cur and cur_tok + t > cc.max_tokens:
                    flush("size")
                cur.append(piece)
                cur_tok += t
            continue
        # table
        if cur and not (overlap and len(cur) == 1):
            flush("table")
        cur, cur_tok, overlap = [], 0, ""
        for part in _table_chunks(el, tok, cc.max_tokens):
            part.update({"content_type": "table", "section_path": list(section_path), "table_ids": [el["table_id"]],
                         "status": el["status"], "row_role": el.get("row_role")})
            out.append(part)
        cur_sp = list(section_path)
    flush("page_end")
    final = []
    for c in out:                                      # size guard: never emit a text chunk above max_tokens
        if c["content_type"] == "text" and tok(c["text"]) > cc.max_tokens:
            for k, piece in enumerate(_split_long(c["text"], tok, cc.max_tokens - 4)):
                final.append({**c, "text": piece, "overlap": c.get("overlap", 0) if k == 0 else 0})
        else:
            final.append(c)
    return [c for c in final if c["text"].strip()]
