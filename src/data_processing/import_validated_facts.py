"""Import manually validated facts (validated_facts.json from the private review pack) as a separate shard.

The corrected native corpus is not modified. Output <kb>/shards/validated/:
  chunks.jsonl       content_type 'validated_fact', verification_status 'verified' (manual), one per approved fact/row group
  validations.jsonl  overlay on existing ids. status 'verified_manual': the original was approved as printed (retrieval may
                     include it). status 'superseded_by_manual_correction': the original stays unverified; retrieval should
                     use replacement_chunk_ids instead. A correction never promotes the original chunk or table.

Item kinds (decision approve|correct; reject/undecided/superseded are skipped):
  line   statement as printed (from an unverified/OCR chunk)          provenance extracted; approve -> overlay on the chunk
  mark   symbol in a table cell: row, column, meaning from the legend  provenance derived (symbol interpreted by reviewer)
  table  whole table as printed (Markdown)                             approve -> overlay; correct -> fact chunks + superseded
  added  doc_id ; page ; statement found manually                      provenance extracted
Source document/page must exist in the source shards. Console output is aggregate-only.

  python -I src/data_processing/import_validated_facts.py <validated_facts.json> [--shards pdf_core office]
Env: SFS_KB_DIR."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_processing.common.contract import NITISH_KEYS, SCHEMA_VERSION, find_products, product_key, short_hash  # noqa: E402
from data_processing.common.io import read_jsonl, say, write_jsonl  # noqa: E402

MAX_TOKENS = 768


def _tok(s: str) -> int:
    return -(-len(s) // 4)


def _table_groups(md: str) -> list[str]:
    """Split a Markdown table into <= MAX_TOKENS groups, repeating the header and separator lines."""
    lines = [ln for ln in md.splitlines() if ln.strip()]
    sep = next((i for i, ln in enumerate(lines) if re.fullmatch(r"\s*\|?[\s:|\-]+\|?\s*", ln) and "-" in ln), None)
    head = lines[:sep + 1] if sep is not None else lines[:1]
    body = lines[len(head):]
    groups, cur = [], []
    for ln in body:
        if cur and _tok("\n".join(head + cur + [ln])) > MAX_TOKENS:
            groups.append("\n".join(head + cur))
            cur = []
        cur.append(ln)
    if cur or not groups:
        groups.append("\n".join(head + cur))
    return groups


def build(items: list[dict], manifest: dict, pages: dict, chunks_by_id: dict, tables: dict, validated_at: str):
    out_chunks, overlay, st = [], [], Counter()
    seq = Counter()

    def chunk(did, page, text, item, provenance, source_method, extra_loc=None):
        d, pg = manifest[did], pages.get((did, page), {})
        seq[(did, page)] += 1
        prods, cands = find_products(text)
        fid = "f_" + short_hash(did, page, text)
        ch = {"doc_id": did, "doc_title": d.get("doc_title"), "doc_type": d.get("doc_type", "other"),
              "language": pg.get("language") or "UNKNOWN", "version": d.get("version"), "date": d.get("date"),
              "file_path": d.get("file_path"), "page": page, "section": None, "products": prods,
              "text": text, "chunk_id": f"{did}:p{page:04d}:m{seq[(did, page)]:03d}", "content_type": "validated_fact",
              "language_source": "page" if pg.get("language") not in (None, "UNKNOWN") else None,
              "embed_text": f"{d.get('doc_title')} | p. {page}\n{text}", "section_path": [],
              "locator": {"kind": "pdf_page", "page": page, "bbox": item.get("bbox"), **(extra_loc or {})},
              "pdf_page_label": pg.get("pdf_page_label"), "printed_page": pg.get("printed_page"),
              "printed_page_status": pg.get("printed_page_status"), "file_paths": d.get("file_paths"),
              "doc_title_source": d.get("doc_title_source"), "doc_type_rule": d.get("doc_type_rule"),
              "version_source": d.get("version_source"), "date_raw": d.get("date_raw"), "date_precision": d.get("date_precision"),
              "date_source": d.get("date_source"), "product_keys": [product_key(x) for x in prods],
              "products_provenance": "extracted_from_text", "product_candidates": cands, "table_ids": [],
              "image_ids": [], "fact_ids": [fid], "row_role": None, "part": None, "table_format": None,
              "tokens": _tok(text), "overlap_tokens": 0, "ocr": source_method.startswith("region") or item.get("ocr", False),
              "provenance": provenance, "verification_status": "verified",
              "verification": {"method": "manual_validation", "source_method": source_method, "decision": item["decision"],
                               "validated_at": validated_at, "review_item": item.get("id")},
              "warnings": [], "schema_version": SCHEMA_VERSION, "record_type": "chunk"}
        assert list(ch)[:11] == NITISH_KEYS
        out_chunks.append(ch)

    for it in items:
        dec, kind = it.get("decision"), it.get("kind")
        if dec not in ("approve", "correct"):
            st["skipped_" + str(dec)] += 1
            continue
        did, page = it.get("doc_id"), it.get("page")
        if did not in manifest or not isinstance(page, int) or not (1 <= page <= (manifest[did].get("pages") or 0)):
            st["rejected_unknown_source"] += 1
            continue
        if kind == "line":
            text = re.sub(r"[ \t]+", " ", (it.get("text") or "").strip())
            if not text:
                st["rejected_empty"] += 1
                continue
            src = chunks_by_id.get(it.get("chunk_id"))
            method = "region_tesseract" if it.get("ocr") else "native_text_unverified_chunk"
            chunk(did, page, text, it, "extracted", method, {"source_chunk_id": it.get("chunk_id")})
            if dec == "approve" and src is not None:
                overlay.append({"record_type": "validation", "target_type": "chunk", "target_id": src["chunk_id"],
                                "doc_id": did, "page": page, "status": "verified_manual", "validated_at": validated_at})
        elif kind == "mark":
            row, col = (it.get("row_label") or "").strip(), (it.get("column_label") or "").strip()
            meaning = (it.get("meaning") or "").strip()
            if not row or not col:
                st["rejected_mark_without_labels"] += 1
                continue
            cap = (it.get("caption") or "").strip()
            text = (f"{cap}: " if cap else "") + f"{row} - {col}: " + (meaning or "marked (symbol in table cell)")
            chunk(did, page, text, it, "derived", "pixel_ink_mark",
                  {"source_table_id": it.get("table_id"), "row": it.get("r"), "col": it.get("c")})
        elif kind == "table":
            t = tables.get(it.get("table_id"))
            if t is None:
                st["rejected_unknown_table"] += 1
                continue
            ov = {"record_type": "validation", "target_type": "table", "target_id": t["table_id"],
                  "chunk_ids": it.get("chunk_ids") or [], "doc_id": did, "page": page,
                  "status": "verified_manual", "validated_at": validated_at}
            if dec == "correct":                                   # original stays unverified; point to the replacement
                first = len(out_chunks)
                for g in _table_groups(it.get("text") or ""):
                    chunk(did, page, g, it, "extracted", "manual_table_correction", {"source_table_id": t["table_id"]})
                ov.update(status="superseded_by_manual_correction",
                          replacement_chunk_ids=[c["chunk_id"] for c in out_chunks[first:]])
            overlay.append(ov)
        elif kind == "added":
            text = (it.get("text") or "").strip()
            if not text:
                st["rejected_empty"] += 1
                continue
            chunk(did, page, text, it, "extracted", "manual_reading")
        else:
            st["rejected_unknown_kind"] += 1
            continue
        st[f"accepted_{kind}"] += 1
    big = [c["chunk_id"] for c in out_chunks if c["tokens"] > MAX_TOKENS]
    if big:
        raise SystemExit(f"{len(big)} fact chunks exceed {MAX_TOKENS} tokens")
    return out_chunks, overlay, st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("validated_json")
    ap.add_argument("--shards", nargs="+", default=["pdf_core", "office"])
    a = ap.parse_args()
    kb = Path(os.environ["SFS_KB_DIR"])
    V = json.loads(Path(a.validated_json).read_text(encoding="utf-8"))
    manifest, pages, chunks_by_id, tables = {}, {}, {}, {}
    for s in a.shards:
        sh = kb / "shards" / s
        manifest.update({d["doc_id"]: d for d in read_jsonl(sh / "manifest.jsonl")})
        pages.update({(p["doc_id"], p["page"]): p for p in read_jsonl(sh / "pages.jsonl")})
        chunks_by_id.update({c["chunk_id"]: c for c in read_jsonl(sh / "chunks.jsonl")})
        tables.update({t["table_id"]: t for t in read_jsonl(sh / "tables.jsonl")})
    ch, ov, st = build(V.get("items", []), manifest, pages, chunks_by_id, tables, V.get("validated_at", ""))
    out = kb / "shards" / "validated"
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "chunks.jsonl", ch)
    write_jsonl(out / "validations.jsonl", ov)
    say(f"import-validated-facts: {len(ch)} fact chunks, {len(ov)} overlay records; " + json.dumps(dict(st)))


if __name__ == "__main__":
    main()
