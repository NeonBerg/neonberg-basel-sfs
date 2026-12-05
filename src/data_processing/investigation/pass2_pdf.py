"""Pass 2 — PDF structure and extraction-difficulty analysis.

Corpus-wide (every page of every unique PDF, via pypdfium2):
  page count, page size/rotation, PDF page labels, text-layer characters,
  garbled-text ratio, image/path/text object counts, image page coverage,
  embedded image pixel sizes, page class (text / scanned / ocr-layer / graphics / blank / failed),
  printed page-number heuristic, language (doc and page level), outline (bookmarks), tagged PDF.

Sample-based (pdfplumber, first N pages per document, evenly spaced; default N=25):
  ruled-table detection, multi-column layout signal, heading-size signal.

Private: private/pdf_docs.csv, private/pdf_pages.csv, private/pdf_idtokens.jsonl (for pass 3/4)
Public:  public/pass2_summary.json

Usage:
  python -I src/data_processing/investigation/pass2_pdf.py --dataset <root> --out <private_out> [--workers 3] [--table-pages 25]
"""
from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (Timer, base_parser, counter, describe, detect_language, err_name, histogram,  # noqa: E402
                    id_like_tokens, peak_rss_mb, read_csv, resolve_paths, say, setup_private_logging,
                    token_shape, write_csv, write_private_json, write_public_json)

PRINTED_NO = re.compile(
    r"^(?:(?:page|seite|p\.|pag\.?|pagina|página)\s*)?(\d{1,4})(?:\s*(?:/|of|von|de|di|sur)\s*\d{1,4})?$",
    re.IGNORECASE)
_PRIV: Path | None = None


def _init_worker(priv: str) -> None:
    global _PRIV
    _PRIV = Path(priv)
    setup_private_logging(_PRIV, "pass2_worker")


def _bad_char_ratio(text: str) -> float:
    nonws = [c for c in text if not c.isspace()]
    if not nonws:
        return 0.0
    bad = sum(1 for c in nonws if c == "�" or unicodedata.category(c) in ("Co", "Cc", "Cn"))
    return bad / len(nonws)


def _classify(nonws: int, bad: float, img_cov: float, n_img: int, n_path: int, n_textobj: int, failed: bool) -> str:
    if failed:
        return "text_extraction_failed"
    if nonws == 0 and n_img == 0 and n_path == 0 and n_textobj == 0:
        return "blank"
    if nonws < 20:
        if img_cov >= 0.5:
            return "scanned_image_no_text"
        if n_img or n_path:
            return "graphics_low_text"
        return "near_blank"
    if bad > 0.3:
        return "text_garbled"
    if img_cov >= 0.85:
        return "fullpage_image_with_text_layer"
    return "text"


def _printed_number(text: str):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for l in lines[:3] + lines[-3:]:
        m = PRINTED_NO.match(l)
        if m:
            return int(m.group(1))
    return None


def _plumber_signals(path: str, indices: list[int], log) -> dict:
    """Ruled tables, multi-column and heading-size signals on selected pages."""
    import pdfplumber
    res = {"pages_checked": 0, "pages_with_ruled_tables": 0, "ruled_tables": 0, "table_cells": 0,
           "pages_multicolumn_signal": 0, "pages_heading_signal": 0, "plumber_errors": 0, "plumber_seconds": 0.0,
           "page_flags": {}}
    t = Timer()
    try:
        with pdfplumber.open(path) as pdf:
            for i in indices:
                try:
                    page = pdf.pages[i]
                    tables = page.find_tables()
                    words = page.extract_words(extra_attrs=["size"])
                    W = float(page.width)
                    multicol = False
                    if len(words) >= 40:
                        rows = defaultdict(lambda: [0, 0, 0])  # left-only, right-only, crossing centre
                        for w in words:
                            key = round(float(w["top"]) / 4)
                            if float(w["x1"]) < W * 0.5:
                                rows[key][0] += 1
                            elif float(w["x0"]) > W * 0.5:
                                rows[key][1] += 1
                            else:
                                rows[key][2] += 1
                        crossing = sum(1 for r in rows.values() if r[2])
                        both = sum(1 for r in rows.values() if r[0] and r[1] and not r[2])
                        left_only = sum(1 for r in rows.values() if r[0] and not r[1] and not r[2])
                        right_only = sum(1 for r in rows.values() if r[1] and not r[0] and not r[2])
                        n = len(rows)
                        multicol = n >= 10 and crossing / n < 0.15 and (both + min(left_only, right_only)) / n > 0.4
                    heading = False
                    if words:
                        sizes = [round(float(w["size"]), 1) for w in words]
                        body = max(set(sizes), key=sizes.count)
                        heading = any(s >= body * 1.25 for s in sizes)
                    nt = len(tables)
                    res["pages_checked"] += 1
                    res["ruled_tables"] += nt
                    res["table_cells"] += sum(len(tb.cells) for tb in tables)
                    res["pages_with_ruled_tables"] += 1 if nt else 0
                    res["pages_multicolumn_signal"] += 1 if multicol else 0
                    res["pages_heading_signal"] += 1 if heading else 0
                    res["page_flags"][i] = (nt, multicol, heading)
                    page.close()
                except Exception:
                    res["plumber_errors"] += 1
                    log.exception("pdfplumber page failed")
    except Exception:
        res["plumber_errors"] += 1
        log.exception("pdfplumber open failed")
    res["plumber_seconds"] = t.s()
    return res


def analyze_pdf(task: dict) -> dict:
    import logging
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    log = logging.getLogger("pass2")
    t = Timer()
    path, fid = task["path"], task["file_id"]
    doc = {"file_id": fid, "sha256": task["sha256"], "size": int(task["size"]), "status": "ok", "error": "",
           "encrypted_or_password": False}
    pages_out: list[dict] = []
    tokens: set[str] = set()
    try:
        pdf = pdfium.PdfDocument(path)
    except Exception as e:
        msg = str(e).lower()
        doc["status"] = "password_protected" if "password" in msg else "open_failed"
        doc["encrypted_or_password"] = "password" in msg
        doc["error"] = err_name(e)
        log.warning("open failed for %s: %s", fid, e)
        doc.update(seconds=t.s(), peak_rss_mb=peak_rss_mb())
        return {"doc": doc, "pages": [], "tokens": []}

    try:
        n = len(pdf)
        doc["pages"] = n
        doc["pdf_version"] = pdf.get_version()
        try:
            doc["tagged"] = bool(pdf.is_tagged())
        except Exception:
            doc["tagged"] = None
        try:
            doc["outline_entries"] = sum(1 for _ in pdf.get_toc(max_depth=6))
        except Exception:
            doc["outline_entries"] = None
        try:
            md = pdf.get_metadata_dict()
        except Exception:
            md = {}
        doc["meta_title"] = md.get("Title", "")          # private only
        doc["meta_producer"] = md.get("Producer", "")
        doc["meta_creator"] = md.get("Creator", "")
        doc["meta_creation"] = md.get("CreationDate", "")
        doc["meta_mod"] = md.get("ModDate", "")

        lang_sample, lang_pages = [], []
        for i in range(n):
            prec = {"file_id": fid, "page_index": i}
            page = None
            try:
                page = pdf[i]
                w, h = page.get_size()
                prec.update(width_pt=round(w, 1), height_pt=round(h, 1), rotation=page.get_rotation())
                try:
                    prec["page_label"] = pdf.get_page_label(i) or ""
                except Exception:
                    prec["page_label"] = ""
                failed = False
                text = ""
                try:
                    tp = page.get_textpage()
                    text = tp.get_text_range() or ""
                    tp.close()
                except Exception:
                    failed = True
                    log.exception("text failed %s p%d", fid, i)
                n_img = n_path = n_textobj = 0
                cov = 0.0
                max_px = 0
                area = max(w * h, 1.0)
                for obj in page.get_objects(max_depth=4):
                    if obj.type == raw.FPDF_PAGEOBJ_IMAGE:
                        n_img += 1
                        try:
                            l, b, r, tt = obj.get_bounds()
                            cov += max(0.0, (r - l)) * max(0.0, (tt - b)) / area
                        except Exception:
                            pass
                        try:
                            pw, ph = obj.get_px_size()
                            max_px = max(max_px, pw * ph)
                        except Exception:
                            pass
                    elif obj.type == raw.FPDF_PAGEOBJ_PATH:
                        n_path += 1
                    elif obj.type == raw.FPDF_PAGEOBJ_TEXT:
                        n_textobj += 1
                nonws = sum(1 for c in text if not c.isspace())
                bad = _bad_char_ratio(text)
                cov = min(cov, 1.0)
                prec.update(chars=nonws, bad_char_ratio=round(bad, 3), n_images=n_img, n_paths=n_path,
                            n_text_objs=n_textobj, image_coverage=round(cov, 3), max_image_px=max_px)
                prec["page_class"] = _classify(nonws, bad, cov, n_img, n_path, n_textobj, failed)
                prec["printed_number"] = _printed_number(text) if nonws else None
                if nonws >= 200 and prec["page_class"] in ("text", "fullpage_image_with_text_layer"):
                    pl = detect_language(text)
                    prec["lang"] = pl or ""
                    if pl:
                        lang_pages.append(pl)
                    if sum(len(s) for s in lang_sample) < 15000:
                        lang_sample.append(text[:3000])
                else:
                    prec["lang"] = ""
                tokens |= id_like_tokens(text)
            except Exception as e:
                prec["page_class"] = "page_load_failed"
                prec["error"] = err_name(e)
                log.exception("page failed %s p%d", fid, i)
            finally:
                if page is not None:
                    page.close()
            pages_out.append(prec)

        doc["lang_doc"] = detect_language("\n".join(lang_sample)) or ""
        lc = counter(lang_pages)
        doc["page_lang_counts"] = json.dumps(lc)
        doc["multilingual_pages"] = sum(1 for v in lc.values() if v >= 2) >= 2
    except Exception as e:
        doc["status"] = "analysis_failed"
        doc["error"] = err_name(e)
        log.exception("analysis failed %s", fid)
    finally:
        pdf.close()

    # pdfplumber sample
    n = doc.get("pages", 0) or 0
    cap = task["table_pages"]
    idx = list(range(n)) if n <= cap else sorted({round(k * (n - 1) / (cap - 1)) for k in range(cap)})
    if n and doc["status"] == "ok":
        pl = _plumber_signals(path, idx, log)
        flags = pl.pop("page_flags")
        doc.update(pl)
        for p in pages_out:
            f = flags.get(p["page_index"])
            if f:
                p["ruled_tables"], p["multicolumn_signal"], p["heading_signal"] = f

    classes = counter(p.get("page_class") for p in pages_out)
    doc["page_classes"] = json.dumps(classes)
    textish = classes.get("text", 0) + classes.get("fullpage_image_with_text_layer", 0)
    scanned = classes.get("scanned_image_no_text", 0)
    doc["doc_text_type"] = ("no_pages" if not n else "born_digital_text" if textish >= 0.9 * n
                            else "scanned" if scanned >= 0.8 * n else "mixed")
    labels = [p.get("page_label", "") for p in pages_out]
    doc["has_page_labels"] = any(labels)
    doc["labels_differ_from_index"] = any(l and l != str(p["page_index"] + 1) for l, p in zip(labels, pages_out))
    offs = [p["printed_number"] - (p["page_index"] + 1) for p in pages_out if p.get("printed_number") is not None]
    doc["printed_number_pages"] = len(offs)
    doc["printed_offset_mode"] = max(set(offs), key=offs.count) if offs else ""
    doc["chars_total"] = sum(p.get("chars", 0) for p in pages_out)
    doc["images_total"] = sum(p.get("n_images", 0) for p in pages_out)
    doc["id_like_tokens"] = len(tokens)
    doc.update(seconds=t.s(), peak_rss_mb=peak_rss_mb())
    return {"doc": doc, "pages": pages_out, "tokens": sorted(tokens)}


def main() -> None:
    ap = base_parser(__doc__)
    ap.add_argument("--table-pages", type=int, default=25, help="max pages per PDF for pdfplumber signals")
    ap.add_argument("--limit", type=int, default=0, help="analyse only the first N unique PDFs (smoke test)")
    ap.add_argument("--fresh", action="store_true", help="ignore and delete the checkpoint")
    ap.add_argument("--stall-timeout", type=int, default=900, help="abort (resumable) if no document finishes for N s")
    args = ap.parse_args()
    dataset, out, priv, pub = resolve_paths(args)
    log = setup_private_logging(priv, "pass2")
    t = Timer()

    inv = read_csv(priv / "inventory.csv")
    pdf_rows = [r for r in inv if r["format"].startswith("pdf")]
    uniq = {}
    for r in pdf_rows:
        uniq.setdefault(r["sha256"], r)
    tasks = [{"path": str(dataset / r["rel_path"]), "file_id": r["file_id"], "sha256": r["sha256"],
              "size": r["size"], "table_pages": max(2, args.table_pages)}
             for r in sorted(uniq.values(), key=lambda r: -int(r["size"]))]
    if args.limit:
        tasks = tasks[: args.limit]

    # checkpoint/resume: one JSON line per finished document, flushed immediately
    ckpt = priv / "pass2_checkpoint.jsonl"
    if args.fresh and ckpt.exists():
        ckpt.unlink()
    done: dict[str, dict] = {}
    if ckpt.exists():
        with open(ckpt, encoding="utf-8") as f:
            for line in f:
                try:
                    o = json.loads(line)
                    done[o["doc"]["file_id"]] = o
                except Exception:
                    pass  # truncated last line after a kill
    todo = [tk for tk in tasks if tk["file_id"] not in done]
    say(f"pass2: {len(pdf_rows)} PDF files, {len(uniq)} unique by hash; {len(done)} already in checkpoint, "
        f"analysing {len(todo)} with {args.workers} workers (pdfplumber cap {args.table_pages} pages/doc)")

    if todo:
        # No worker recycling (max_tasks_per_child hangs ProcessPoolExecutor on Windows/3.12).
        ex = ProcessPoolExecutor(max_workers=args.workers, initializer=_init_worker, initargs=(str(priv),))
        futs = {ex.submit(analyze_pdf, tk): tk for tk in todo}
        pending = set(futs)
        k = 0
        with open(ckpt, "a", encoding="utf-8") as ck:
            while pending:
                finished, pending = wait(pending, timeout=args.stall_timeout, return_when=FIRST_COMPLETED)
                if not finished:  # watchdog: nothing finished for stall_timeout seconds
                    say(f"STALL: no document finished within {args.stall_timeout} s; {len(done)}/{len(tasks)} "
                        f"checkpointed; rerun to resume")
                    for p in list(getattr(ex, "_processes", {}).values()):
                        p.terminate()
                    ck.flush()
                    os._exit(3)
                for fut in finished:
                    k += 1
                    try:
                        res = fut.result()
                    except Exception as e:
                        tk = futs[fut]
                        log.exception("worker crashed for %s", tk["file_id"])
                        res = {"doc": {"file_id": tk["file_id"], "sha256": tk["sha256"], "size": int(tk["size"]),
                                       "status": "worker_crashed", "error": err_name(e)}, "pages": [], "tokens": []}
                    done[res["doc"]["file_id"]] = res
                    ck.write(json.dumps(res, ensure_ascii=False, default=str) + "\n")
                    ck.flush()
                    if k % 25 == 0 or k == len(todo):
                        say(f"  {len(done)}/{len(tasks)} PDFs, {t.s():.0f} s elapsed")
        ex.shutdown(wait=True)
    errors = sum(1 for r in done.values() if r["doc"].get("status") == "worker_crashed")

    results = [done[tk["file_id"]] for tk in tasks if tk["file_id"] in done]
    docs = [r["doc"] for r in results]
    pages = [p for r in results for p in r["pages"]]
    with open(priv / "pdf_idtokens.jsonl", "w", encoding="utf-8") as tokf:
        for r in results:
            tokf.write(json.dumps({"file_id": r["doc"]["file_id"], "tokens": r["tokens"]}, ensure_ascii=False) + "\n")

    write_csv(priv / "pdf_docs.csv", docs)
    write_csv(priv / "pdf_pages.csv", pages)

    ok = [d for d in docs if d.get("status") == "ok"]
    pc = counter(p.get("page_class") for p in pages)
    all_tokens = []
    with open(priv / "pdf_idtokens.jsonl", encoding="utf-8") as f:
        for line in f:
            all_tokens.extend(json.loads(line)["tokens"])
    token_docs = counter(all_tokens)
    checked = sum(d.get("pages_checked", 0) for d in ok)
    langs_doc = counter(d.get("lang_doc") or "undetected" for d in ok)

    def _year(s):
        m = re.search(r"(19|20)\d\d", s or "")
        return m.group(0) if m else "none"

    def _producer_family(s):
        s = (s or "").lower()
        for k, lab in (("indesign", "Adobe InDesign"), ("illustrator", "Adobe Illustrator"), ("word", "MS Word"),
                       ("powerpoint", "MS PowerPoint"), ("excel", "MS Excel"), ("distiller", "Acrobat Distiller"),
                       ("acrobat", "Adobe Acrobat (other)"), ("pdf library", "Adobe PDF Library"),
                       ("ghostscript", "Ghostscript"), ("scan", "scanner software"), ("quartz", "macOS Quartz"),
                       ("itext", "iText"), ("reportlab", "ReportLab"), ("libreoffice", "LibreOffice"),
                       ("pdfium", "PDFium"), ("cairo", "cairo"), ("skia", "Skia/Chrome"), ("qt", "Qt"),
                       ("tcpdf", "TCPDF"), ("fpdf", "FPDF"), ("wkhtml", "wkhtmltopdf")):
            if k in s:
                return lab
        return "empty" if not s else "other"

    summary = {
        "scope": {"corpus_wide": "pypdfium2 statistics over every page of every unique PDF",
                  "sample_based": f"pdfplumber table/layout/heading signals on up to {args.table_pages} evenly spaced pages per PDF",
                  "pdf_files": len(pdf_rows), "unique_pdfs": len(uniq), "analysed": len(tasks)},
        "documents": {
            "status": counter(d.get("status") for d in docs),
            "password_or_encrypted": sum(1 for d in docs if d.get("encrypted_or_password")),
            "doc_text_type": counter(d.get("doc_text_type") for d in ok),
            "pages_per_doc": describe(d.get("pages", 0) for d in ok),
            "pages_per_doc_histogram": histogram((d.get("pages", 0) for d in ok), [2, 3, 5, 10, 20, 50, 100, 200, 500]),
            "tagged_pdfs": sum(1 for d in ok if d.get("tagged")),
            "with_outline_bookmarks": sum(1 for d in ok if d.get("outline_entries")),
            "pdf_version": counter(d.get("pdf_version") for d in ok),
            "producer_family": counter(_producer_family(d.get("meta_producer")) for d in ok),
            "creator_family": counter(_producer_family(d.get("meta_creator")) for d in ok),
            "creation_year": counter(_year(d.get("meta_creation")) for d in ok),
            "modification_year": counter(_year(d.get("meta_mod")) for d in ok),
            "has_title_metadata": sum(1 for d in ok if d.get("meta_title")),
        },
        "pages": {
            "total_pages": len(pages),
            "page_class": pc,
            "page_class_definitions": {
                "text": ">=20 non-whitespace chars in the text layer, <85% image coverage, <30% garbled chars",
                "fullpage_image_with_text_layer": "text layer present and images cover >=85% of the page (OCR'd scan or image-backed design)",
                "scanned_image_no_text": "<20 chars and images cover >=50% of the page -> needs OCR",
                "graphics_low_text": "<20 chars, vector paths or small images (drawings, diagrams, covers)",
                "near_blank": "<20 chars and no images/paths",
                "blank": "no text, images or paths at all",
                "text_garbled": ">30% replacement/private-use/control chars (broken font encoding) -> needs OCR",
                "text_extraction_failed": "pdfium text extraction raised an error",
                "page_load_failed": "page could not be loaded"},
            "chars_per_text_page": describe(p.get("chars", 0) for p in pages if p.get("page_class") == "text"),
            "total_text_chars": sum(p.get("chars", 0) for p in pages),
            "estimated_tokens_chars_div_4": sum(p.get("chars", 0) for p in pages) // 4,
            "rotated_pages": sum(1 for p in pages if p.get("rotation")),
            "page_size_pt": counter(f"{round(min(p.get('width_pt', 0), p.get('height_pt', 0)))}x{round(max(p.get('width_pt', 0), p.get('height_pt', 0)))}"
                                    for p in pages if p.get("width_pt")),
            "landscape_pages": sum(1 for p in pages if p.get("width_pt", 0) > p.get("height_pt", 0)),
        },
        "embedded_images": {
            "total_image_objects": sum(p.get("n_images", 0) for p in pages),
            "pages_with_images": sum(1 for p in pages if p.get("n_images")),
            "docs_with_images": sum(1 for d in ok if d.get("images_total")),
            "image_objects_per_page": describe(p.get("n_images", 0) for p in pages),
            "largest_image_on_page_megapixels": histogram((p.get("max_image_px", 0) / 1e6 for p in pages if p.get("n_images")),
                                                          [0.01, 0.1, 0.5, 1, 2, 5, 10]),
            "note": "counts image objects (incl. inside form XObjects, depth<=4); repeated logos count each time; not deduplicated",
        },
        "page_numbering": {
            "docs_with_pdf_page_labels": sum(1 for d in ok if d.get("has_page_labels")),
            "docs_labels_differ_from_index": sum(1 for d in ok if d.get("labels_differ_from_index")),
            "docs_with_detected_printed_numbers": sum(1 for d in ok if d.get("printed_number_pages")),
            "printed_offset_mode_distribution": counter(d.get("printed_offset_mode") for d in ok if d.get("printed_number_pages")),
            "note": "printed number = standalone number (optionally 'Page/Seite n [of m]') in the first/last 3 text lines; heuristic",
        },
        "tables_layout_sample": {
            "pages_checked": checked,
            "pages_with_ruled_tables": sum(d.get("pages_with_ruled_tables", 0) for d in ok),
            "ruled_tables_found": sum(d.get("ruled_tables", 0) for d in ok),
            "table_cells_found": sum(d.get("table_cells", 0) for d in ok),
            "docs_with_any_ruled_table": sum(1 for d in ok if d.get("ruled_tables")),
            "pages_multicolumn_signal": sum(d.get("pages_multicolumn_signal", 0) for d in ok),
            "docs_with_multicolumn_signal": sum(1 for d in ok if d.get("pages_multicolumn_signal")),
            "pages_heading_signal": sum(d.get("pages_heading_signal", 0) for d in ok),
            "plumber_errors": sum(d.get("plumber_errors", 0) for d in ok),
            "method": {
                "ruled_tables": "pdfplumber find_tables(), default 'lines' strategy: finds tables drawn with ruling lines/rect edges",
                "limitations": ["misses whitespace-aligned (borderless) tables -> undercount",
                                "can flag boxed layouts, forms and drawing frames as tables -> overcount",
                                "multi-page tables reported per page; merged/nested cells not resolved",
                                "sample of evenly spaced pages for long documents"],
                "multicolumn": "word rows split left/right of the page centre with <15% rows crossing it; tables can trigger it",
                "heading": "any word with font size >=1.25x the page's modal word size"},
        },
        "language": {
            "doc_primary_language": langs_doc,
            "docs_with_>=2_page_languages(>=2 pages each)": sum(1 for d in ok if d.get("multilingual_pages")),
            "page_language": counter(p.get("lang") for p in pages if p.get("lang")),
            "method": "langdetect (seed 0) on text pages with >=200 chars; unreliable on short/technical or mixed text",
        },
        "identifier_like_tokens": {
            "distinct_tokens_corpus": len(token_docs),
            "tokens_in_>=2_docs": sum(1 for v in token_docs.values() if v >= 2),
            "tokens_per_doc": describe(d.get("id_like_tokens", 0) for d in ok),
            "top_token_shapes(A=letters,9=digits,n=run length)": dict(list(counter(token_shape(tk) for tk in token_docs).items())[:25]),
            "note": "alphanumeric tokens >=5 chars with >=1 digit; includes dimensions, norms, dates, not only article numbers",
        },
        "performance": {
            "wall_seconds": t.s(), "workers": args.workers,
            "doc_seconds": describe(d.get("seconds", 0) for d in docs),
            "pdfplumber_seconds_per_checked_page": (round(sum(d.get("plumber_seconds", 0) for d in ok) / checked, 3) if checked else None),
            "pdfium_pages_per_second_per_worker": (round(len(pages) / max(1e-9, sum(d.get("seconds", 0) - d.get("plumber_seconds", 0) for d in ok)), 1) if ok else None),
            "worker_peak_rss_mb": describe(d.get("peak_rss_mb") for d in docs),
            "worker_crashes": errors,
        },
    }
    write_private_json(priv / "pass2_stats_private.json", summary)
    write_public_json(pub, priv, dataset, "pass2_summary.json", summary)
    say(f"pass2 done in {t.s():.0f} s: {len(ok)}/{len(docs)} docs ok, {len(pages)} pages, classes {pc}")


if __name__ == "__main__":
    main()
