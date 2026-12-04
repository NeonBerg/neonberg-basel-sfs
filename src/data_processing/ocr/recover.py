"""Targeted OCR recovery (Tesseract 5, local) for pages flagged partial / failed / garbled in a PDF shard.

Native text is kept; OCR lines already present in the native text layer are dropped (no duplicate content).
OCR chunks are always verification_status='unverified', ocr=True, and carry engine/confidence in `locator`.
Runs on the per-document caches (idempotent: pages with a recorded OCR attempt are skipped).
"""
from __future__ import annotations

import csv
import difflib
import io
import os
import re
import subprocess
import tempfile
from pathlib import Path

from data_processing.common.contract import NITISH_KEYS, SCHEMA_VERSION, ChunkConfig, find_products, product_key, short_hash
from data_processing.pdf_engine.engine import _lang, _split_long

OCR_CODES = {"PAGE_TEXT_SPARSE", "PAGE_NO_TEXT_LAYER", "PAGE_TEXT_GARBLED"}
LANG_MAP = {"DE": "deu", "EN": "eng", "FR": "fra", "IT": "ita"}
MIN_WORD_CONF = 55
MIN_PAGE_WORDS = 5
DPI = 300


def _alnum(s: str) -> str:
    return re.sub(r"[^0-9a-zà-ÿ]", "", (s or "").lower())


def tesseract_version(exe: str) -> str:
    out = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.splitlines()
    return out[0].strip() if out else "tesseract"


def ocr_pages(task: dict) -> dict:
    """Worker: render + OCR the requested pages of one PDF. Returns {page: {...}} (no content is logged)."""
    import pypdfium2 as pdfium
    os.environ["OMP_THREAD_LIMIT"] = "1"
    out = {}
    pdf = pdfium.PdfDocument(task["path"])
    for p, langs in task["pages"].items():
        p = int(p)
        try:
            img = pdf[p - 1].render(scale=DPI / 72, grayscale=True).to_pil()
            with tempfile.TemporaryDirectory() as td:
                f = Path(td) / "p.png"
                img.save(f)
                r = subprocess.run([task["exe"], str(f), "stdout", "-l", langs, "--psm", "3", "--dpi", str(DPI), "tsv"],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   env={**os.environ, "TESSDATA_PREFIX": task["tessdata"]}, timeout=300)
            rows = list(csv.DictReader(io.StringIO(r.stdout), delimiter="\t", quoting=csv.QUOTE_NONE))
            lines, confs = {}, []
            for w in rows:
                if w.get("level") != "5" or not (w.get("text") or "").strip():
                    continue
                c = float(w["conf"])
                confs.append(c)
                if c < MIN_WORD_CONF:
                    continue
                key = (int(w["block_num"]), int(w["par_num"]), int(w["line_num"]))
                lines.setdefault(key, []).append(w["text"].strip())
            out[p] = {"lines": [" ".join(v) for _, v in sorted(lines.items())], "words": len(confs),
                      "mean_conf": round(sum(confs) / len(confs), 1) if confs else None, "lang": langs, "error": None}
        except Exception as e:
            out[p] = {"lines": [], "words": 0, "mean_conf": None, "lang": langs, "error": type(e).__name__}
    return {"doc_id": task["doc_id"], "pages": out}


def plan(res: dict) -> dict:
    """Pages of one cached document that need OCR -> tesseract language string."""
    codes = {}
    for i in res["issues"]:
        if i["code"] in OCR_CODES and i.get("page"):
            codes[i["page"]] = i["code"]
    doc_langs = [LANG_MAP[l] for l in res["manifest"][0].get("languages") or [] if l in LANG_MAP]
    need = {}
    for pg in res["pages"]:
        if pg["page"] in codes and not pg.get("ocr"):
            pl = LANG_MAP.get(pg.get("language"))
            langs = [pl] if pl else []
            langs += [l for l in doc_langs + ["eng", "deu"] if l not in langs]
            need[pg["page"]] = "+".join(langs[:3])
    return need


def merge(res: dict, ocr: dict, engine: str, cfg: ChunkConfig | None = None) -> dict:
    """Add OCR text of each page to the cached document (chunks, markdown, page record, issues). Returns stats."""
    cfg = cfg or ChunkConfig()
    tok = cfg.tokenizer
    did = res["manifest"][0]["doc_id"]
    m = res["manifest"][0]
    pages = {pg["page"]: pg for pg in res["pages"]}
    native = {}
    for c in res["chunks"]:
        native.setdefault(c["page"], []).append(c["text"])
    st = {"pages_ocr": 0, "pages_text_added": 0, "pages_low_conf": 0, "lines_added": 0, "lines_dup_native": 0,
          "chunks_added": 0, "errors": 0}
    md = res["markdown"]
    for p, o in sorted(ocr.items(), key=lambda kv: int(kv[0])):
        p = int(p)
        pg = pages[p]
        st["pages_ocr"] += 1
        nat_txt = _alnum(" ".join(native.get(p, [])))
        keep, dup = [], 0
        for ln in o["lines"]:
            a = _alnum(ln)
            if len(a) < 2 or sum(ch.isalpha() for ch in ln) < 0.4 * len(ln.replace(" ", "")) and not re.search(r"\d", ln):
                continue                                         # drawing noise
            if a and (a in nat_txt or (len(a) > 15 and difflib.SequenceMatcher(None, a, nat_txt).find_longest_match(
                    0, len(a), 0, len(nat_txt)).size >= 0.8 * len(a))):
                dup += 1
                continue
            keep.append(ln)
        info = {"engine": engine, "dpi": DPI, "lang": o["lang"], "words": o["words"], "mean_conf": o["mean_conf"],
                "min_word_conf": MIN_WORD_CONF, "lines_added": len(keep), "lines_dropped_duplicate_native": dup,
                "error": o["error"]}
        pg["ocr"] = info
        st["lines_dup_native"] += dup
        if o["error"]:
            st["errors"] += 1
            continue
        if o["words"] < MIN_PAGE_WORDS or not keep or (o["mean_conf"] or 0) < 40:
            st["pages_low_conf"] += 1
            info["result"] = "no_usable_text"
            continue
        info["result"] = "text_added_unverified"
        text = "\n".join(keep)
        block = f"<!-- ocr page {p} | {engine} | lang {o['lang']} | mean_conf {o['mean_conf']} | unverified -->\n{text}\n"
        nxt = re.search(rf"^<!-- page {p + 1}( |\|)", md, flags=re.M)
        md = md[:nxt.start()] + block + "\n" + md[nxt.start():] if nxt else md.rstrip() + "\n\n" + block
        pid = pg["page_id"]
        lang = _lang(text, 200)
        lsrc = "chunk" if lang != "UNKNOWN" else None
        if lang == "UNKNOWN" and pg.get("language") not in (None, "UNKNOWN"):
            lang, lsrc = pg["language"], "page"
        base = next((c for c in res["chunks"] if c["page"] == p), None) or next(iter(res["chunks"]), None)
        for k, part in enumerate(_split_long(text, tok, cfg.max_tokens - 4), 1):
            prods, cands = find_products(part)
            cid = f"{pid}:o{k:02d}"
            rec = {"doc_id": did, "doc_title": m.get("doc_title"), "doc_type": m.get("doc_type", "other"), "language": lang,
                   "version": m.get("version"), "date": m.get("date"), "file_path": m["file_path"], "page": p,
                   "section": base["section"] if base and base["page"] == p else None, "products": prods, "text": part,
                   "chunk_id": cid, "content_type": "text", "language_source": lsrc,
                   "embed_text": f"{m.get('doc_title')} | p. {p} (OCR)\n" + part,
                   "section_path": base["section_path"] if base and base["page"] == p else [],
                   "locator": {"kind": "pdf_page", "page": p, "bbox": None, "method": "ocr", "engine": engine,
                               "mean_conf": o["mean_conf"]},
                   "pdf_page_label": pg.get("pdf_page_label"), "printed_page": pg.get("printed_page"),
                   "printed_page_status": pg.get("printed_page_status"), "file_paths": m["file_paths"],
                   "doc_title_source": m.get("doc_title_source"), "doc_type_rule": m.get("doc_type_rule"),
                   "version_source": m.get("version_source"), "date_raw": m.get("date_raw"),
                   "date_precision": m.get("date_precision"), "date_source": m.get("date_source"),
                   "product_keys": [product_key(x) for x in prods], "products_provenance": "derived_from_ocr",
                   "product_candidates": cands, "table_ids": [], "image_ids": [], "fact_ids": [], "row_role": None,
                   "part": k if k > 1 else None, "tokens": tok(part), "overlap_tokens": 0, "ocr": True,
                   "provenance": "extracted", "verification_status": "unverified", "warnings": ["OCR_TEXT_UNVERIFIED"],
                   "schema_version": SCHEMA_VERSION, "record_type": "chunk"}
            assert list(rec)[:11] == NITISH_KEYS
            res["chunks"].append(rec)
            pg["chunk_ids"].append(cid)
            st["chunks_added"] += 1
        if pg["status"] == "failed":
            pg["status"] = "partial"                  # content recovered only by OCR -> still not complete/verified
        st["pages_text_added"] += 1
        st["lines_added"] += len(keep)
        for i in res["issues"]:
            if i.get("page") == p and i["code"] in OCR_CODES:
                i["resolution"] = "ocr_text_added_unverified"
        res["issues"].append({"schema_version": SCHEMA_VERSION, "record_type": "issue",
                              "issue_id": "e_" + short_hash(did, "OCR_TEXT_ADDED", p), "code": "OCR_TEXT_ADDED",
                              "severity": "info", "doc_id": did, "page": p, "record_ids": [pid],
                              "detail": f"{len(keep)} lines, mean_conf {o['mean_conf']}; values need review before use as verified",
                              "fallback": "render_review", "resolved": False})
    res["markdown"] = md
    res["chunks"].sort(key=lambda c: (c["page"], c["chunk_id"]))
    return st
