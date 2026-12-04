"""Import Sid's structured product variants (sfs-corpus variants.jsonl) as evidence, re-validated against the source PDF.

Writes <kb>/shards/variants/{variants,chunks}.jsonl. Every record keeps Sid's original locator and ids
(evidence_origin = sid_sfs_corpus) and gets our own source validation (pypdfium2 text of the article's row band):
article number on the cited page, length and pack quantity in the same row. Chunks: content_type 'product_variant'.

  python -I src/data_processing/import_sid_variants.py <sid_corpus_dir> [--commit faa0048]
Env: SFS_DATASET_DIR, SFS_KB_DIR. Console output is aggregate-only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_processing.common.contract import NITISH_KEYS, SCHEMA_VERSION, normalize_product_code, product_key, short_hash  # noqa: E402
from data_processing.common.io import read_jsonl, say, write_jsonl  # noqa: E402

NUM = re.compile(r"(?<![\d])\d+(?:[.,]\d+)?")
THOUS = re.compile(r"\b\d{1,3}(?:[ '’.]\d{3})+\b")


def floats(s: str) -> set[float]:
    v = {float(re.sub(r"[ '’.]", "", t)) for t in THOUS.findall(s or "")}
    return v | {float(t.replace(",", ".")) for t in NUM.findall(s or "")}


def _bands(task):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(task["path"])
    out = {}
    for page, mn in task["items"]:
        if page > len(pdf):
            out[f"{page}|{mn}"] = {"bands": [], "page_nums": []}
            continue
        pg = pdf[page - 1]
        tp, W = pg.get_textpage(), pg.get_width()
        bands, se = [], tp.search(mn, match_case=False, match_whole_word=False)
        while (r := se.get_next()):
            boxes = [tp.get_charbox(r[0] + k) for k in range(r[1])]
            b, t = min(x[1] for x in boxes), max(x[3] for x in boxes)
            pad = (t - b) * 0.35
            bands.append(tp.get_text_bounded(left=0, bottom=b - pad, right=W, top=t + pad))
        out[f"{page}|{mn}"] = {"bands": bands, "page_nums": sorted(floats(tp.get_text_range()))}
    return task["doc"], out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sid_dir")
    ap.add_argument("--commit", default="faa0048")
    ap.add_argument("--shards", nargs="+", default=["pdf_core"])
    a = ap.parse_args()
    ds, kb = Path(os.environ["SFS_DATASET_DIR"]), Path(os.environ["SFS_KB_DIR"])
    sid = Path(a.sid_dir)
    sdocs = {d["id"]: d for d in read_jsonl(sid / "documents.jsonl")}
    variants = read_jsonl(sid / "variants.jsonl")
    man, pages, by_page = {}, {}, defaultdict(list)
    for s in a.shards:
        sh = kb / "shards" / s
        man.update({d["doc_id"]: d for d in read_jsonl(sh / "manifest.jsonl")})
        pages.update({(p["doc_id"], p["page"]): p for p in read_jsonl(sh / "pages.jsonl")})
        for c in read_jsonl(sh / "chunks.jsonl"):
            by_page[(c["doc_id"], c["page"])].append(c)
    items = defaultdict(set)
    for v in variants:
        m = re.search(r"(?i)page (\d+)", v["locator"])
        v["_page"] = int(m.group(1)) if m else None
        d = sdocs.get(v["document_id"])
        v["_did"] = "d_" + d["sha256"][:16] if d else None
        if v["_page"] and v["_did"] in man:
            items[v["_did"]].add((v["_page"], v["material_number"]))
    src = {}
    with ProcessPoolExecutor(8) as ex:
        for doc, out in ex.map(_bands, [{"doc": d, "path": str(ds / man[d]["file_path"]), "items": sorted(i)}
                                         for d, i in items.items()]):
            src[doc] = out
    recs, chunks, st = [], [], Counter()
    seq = Counter()
    for v in variants:
        did, p, mn = v["_did"], v["_page"], v["material_number"]
        L, Q = v.get("length_mm"), v.get("pack_quantity")
        s = src.get(did, {}).get(f"{p}|{mn}", {"bands": [], "page_nums": []})
        band = set().union(*(floats(b) for b in s["bands"])) if s["bands"] else set()
        on_page = bool(s["bands"])
        len_ok = None if L is None else L in band
        pack_row = Q is not None and Q in band
        pack_page = Q is not None and Q in set(s["page_nums"])
        ours = [c["chunk_id"] for c in by_page.get((did, p), []) if mn in c["text"]]
        ok = on_page and len_ok is not False and pack_row
        status = "verified" if ok else "unverified"
        st[f"status_{status}"] += 1
        st["article_on_page"] += on_page
        st["length_in_row"] += bool(len_ok)
        st["length_given"] += L is not None
        st["pack_in_row"] += pack_row
        st["pack_on_page_only"] += pack_page and not pack_row
        st["ours_chunk_has_article"] += bool(ours)
        d = man.get(did, {})
        vid = "v_" + short_hash(did, p, mn, v.get("code"))
        code = v.get("code") or ""
        rec = {"schema_version": SCHEMA_VERSION, "record_type": "product_variant", "variant_id": vid,
               "product_key": product_key(code) if code else None, "product_code": code,
               "product_code_normalized": normalize_product_code(code) if code else None, "family": v.get("family"),
               "article_number": mn, "length_mm": L, "pack_quantity": Q,
               "doc_id": did, "file_path": d.get("file_path"), "page": p,
               "evidence_origin": f"sid_sfs_corpus@{a.commit}",
               "imported_record": {"locator": v["locator"], "chunk_id": v.get("chunk_id"), "document_id": v.get("document_id"),
                                   "product_id": v.get("product_id")},
               "validation": {"method": "pypdfium2 row band around the article number on the cited page",
                              "article_on_page": on_page, "length_in_row": len_ok, "pack_in_row": pack_row,
                              "pack_on_page": pack_page},
               "pack_association": "row" if pack_row else ("page_block_unconfirmed" if pack_page else "not_found"),
               "our_chunk_ids": ours, "provenance": "derived", "verification_status": status}
        recs.append(rec)
        pg = pages.get((did, p), {})
        seq[(did, p)] += 1
        sec = next((c["section"] for c in by_page.get((did, p), []) if c["chunk_id"] in ours), None)
        pack_txt = f"; packaging quantity {Q} pieces" + ("" if pack_row else " (association with this article not confirmed in the source row)")
        text = (f"Product variant {code or v.get('family') or ''}: article number {mn}"
                + (f"; length {L:g} mm" if L is not None else "") + (pack_txt if Q is not None else "") + ".")
        ch = {"doc_id": did, "doc_title": d.get("doc_title"), "doc_type": d.get("doc_type", "other"),
              "language": pg.get("language") or "UNKNOWN", "version": d.get("version"), "date": d.get("date"),
              "file_path": d.get("file_path"), "page": p, "section": sec, "products": [x for x in (code, mn) if x],
              "text": text, "chunk_id": f"{did}:p{p:04d}:v{seq[(did, p)]:03d}", "content_type": "product_variant",
              "language_source": "page" if pg.get("language") not in (None, "UNKNOWN") else None,
              "embed_text": f"{d.get('doc_title')} | p. {p}\n{text}", "section_path": [sec] if sec else [],
              "locator": {"kind": "pdf_page", "page": p, "bbox": None, "source_locator": v["locator"]},
              "pdf_page_label": pg.get("pdf_page_label"), "printed_page": pg.get("printed_page"),
              "printed_page_status": pg.get("printed_page_status"), "file_paths": d.get("file_paths"),
              "doc_title_source": d.get("doc_title_source"), "doc_type_rule": d.get("doc_type_rule"),
              "version_source": d.get("version_source"), "date_raw": d.get("date_raw"), "date_precision": d.get("date_precision"),
              "date_source": d.get("date_source"), "product_keys": [product_key(x) for x in (code, mn) if x],
              "products_provenance": "imported_structured_record", "product_candidates": [], "table_ids": [],
              "image_ids": [], "fact_ids": [vid], "row_role": "defining", "part": None, "table_format": None,
              "tokens": -(-len(text) // 4), "overlap_tokens": 0, "ocr": False, "provenance": "derived",
              "evidence_origin": f"sid_sfs_corpus@{a.commit}", "verification_status": status, "warnings": [],
              "schema_version": SCHEMA_VERSION, "record_type": "chunk"}
        assert list(ch)[:11] == NITISH_KEYS
        chunks.append(ch)
    out = kb / "shards" / "variants"
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "variants.jsonl", recs)
    write_jsonl(out / "chunks.jsonl", chunks)
    say(f"import-sid-variants: {len(recs)} records; " + json.dumps(dict(st)))


if __name__ == "__main__":
    main()
