"""Essential automated gates for a shard (KB contract v1.1, Part 1 §7.1 — pilot subset).

Returns a report with counts and record IDs only (never content), so it is safe to summarise on the console.
Error-level findings block `kb merge`.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from pathlib import Path

from data_processing.common.contract import DOC_TYPES, NITISH_KEYS, NITISH_TYPES, PAGE_STATUS, PROVENANCE, VSTATUS
from data_processing.common.io import read_jsonl

LANG_RE = re.compile(r"^([A-Z]{2,3}|UNKNOWN)$")


def _ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _read(shard: Path, kind: str) -> list[dict]:
    """<kind>.jsonl, or the numbered parts <kind>.part-NNN.jsonl of a published export."""
    if (shard / f"{kind}.jsonl").exists():
        return read_jsonl(shard / f"{kind}.jsonl")
    out = []
    for p in sorted(shard.glob(f"{kind}.part-*.jsonl")):
        out += read_jsonl(p)
    return out


MAX_TOKENS = 768


def verify_shard(shard: Path, dataset: Path | None = None, check_hash: bool = False) -> dict:
    R = {k: _read(shard, k) for k in ("manifest", "pages", "chunks", "tables", "images", "issues")}
    errors: dict[str, list] = defaultdict(list)
    warns: dict[str, list] = defaultdict(list)
    docs = {d["doc_id"]: d for d in R["manifest"]}

    # 1 schema: Nitish keys + enums
    for c in R["chunks"]:
        cid = c.get("chunk_id", "?")
        if list(c)[:11] != NITISH_KEYS:
            errors["NITISH_KEYS_ORDER_OR_MISSING"].append(cid)
        for k in NITISH_KEYS:
            if k not in c:
                errors["NITISH_KEY_MISSING"].append(f"{cid}:{k}")
            elif not isinstance(c[k], NITISH_TYPES[k]):
                errors["NITISH_KEY_TYPE"].append(f"{cid}:{k}")
        if c.get("doc_type") not in DOC_TYPES:
            errors["DOC_TYPE_ENUM"].append(cid)
        if not LANG_RE.match(str(c.get("language"))):
            errors["LANGUAGE_CODE"].append(cid)
        if c.get("provenance") not in PROVENANCE or c.get("verification_status") not in VSTATUS:
            errors["STATUS_ENUM"].append(cid)
        if c.get("verification_status") == "failed":
            errors["FAILED_CHUNK_INDEXED"].append(cid)
        if c.get("provenance") == "generated" and c.get("verification_status") == "verified":
            errors["GENERATED_MARKED_VERIFIED"].append(cid)
        if not str(c.get("text", "")).strip():
            errors["EMPTY_CHUNK"].append(cid)
        if (c.get("tokens") or 0) > MAX_TOKENS or len(c.get("text") or "") > 4 * MAX_TOKENS:
            errors["CHUNK_OVER_MAX_TOKENS"].append(cid)
        if any(not isinstance(p, str) or not p for p in c.get("products", [])):
            errors["PRODUCTS_NOT_STRINGS"].append(cid)
    for p in R["pages"]:
        if p.get("status") not in PAGE_STATUS:
            errors["PAGE_STATUS_ENUM"].append(p.get("page_id"))
        if p.get("printed_page_status") == "verified":
            warns["PRINTED_PAGE_VERIFIED_NEEDS_SPOTCHECK_LOG"].append(p["page_id"])

    # 2 unique ids
    for kind, key in (("chunks", "chunk_id"), ("pages", "page_id"), ("tables", "table_id"), ("images", "image_id"),
                      ("manifest", "doc_id"), ("issues", "issue_id")):
        dup = [k for k, v in Counter(r.get(key) for r in R[kind]).items() if v > 1]
        if dup:
            errors[f"DUPLICATE_{key.upper()}"].extend(dup)

    # 3 referential integrity
    table_ids = {t["table_id"] for t in R["tables"]}
    page_ids = {p["page_id"] for p in R["pages"]}
    for c in R["chunks"]:
        d = docs.get(c["doc_id"])
        if not d:
            errors["CHUNK_DOC_MISSING"].append(c["chunk_id"])
            continue
        if c["page"] is not None and not (1 <= c["page"] <= (d.get("pages") or 0)):
            errors["CHUNK_PAGE_OUT_OF_RANGE"].append(c["chunk_id"])
        if c["page"] is not None and f"{c['doc_id']}:p{c['page']:04d}" not in page_ids:
            errors["CHUNK_PAGE_RECORD_MISSING"].append(c["chunk_id"])
        if not c["chunk_id"].startswith(f"{c['doc_id']}:p{c['page']:04d}:") if c["page"] is not None else False:
            errors["CHUNK_CROSSES_OR_MISLABELS_PAGE"].append(c["chunk_id"])
        for t in c.get("table_ids", []):
            if t not in table_ids:
                errors["CHUNK_TABLE_MISSING"].append(c["chunk_id"])
        if c["file_path"] != d.get("file_path"):
            errors["CHUNK_FILE_PATH_MISMATCH"].append(c["chunk_id"])
    for t in R["tables"]:
        if t["page_id"] not in page_ids:
            errors["TABLE_PAGE_MISSING"].append(t["table_id"])

    # 4 coverage: every physical page has a record; failed pages carry an issue with a fallback
    pages_by_doc = defaultdict(set)
    for p in R["pages"]:
        pages_by_doc[p["doc_id"]].add(p["page"])
    issues_by_page = defaultdict(list)
    for i in R["issues"]:
        issues_by_page[(i["doc_id"], i.get("page"))].append(i)
    chunks_by_page = Counter((c["doc_id"], c["page"]) for c in R["chunks"])
    for did, d in docs.items():
        n = d.get("pages")
        if n is None:
            if not any(i["doc_id"] == did and i["code"] == "DOC_OPEN_FAILED" for i in R["issues"]):
                errors["DOC_WITHOUT_PAGES_OR_ISSUE"].append(did)
            continue
        missing = set(range(1, n + 1)) - pages_by_doc[did]
        if missing:
            errors["PAGE_RECORDS_MISSING"].append(f"{did}:{len(missing)}")
    for p in R["pages"]:
        key = (p["doc_id"], p["page"])
        if p["status"] == "failed":
            if not any(i["severity"] == "error" and i["fallback"] != "none" for i in issues_by_page[key]):
                errors["FAILED_PAGE_WITHOUT_FALLBACK_ISSUE"].append(p["page_id"])
            if chunks_by_page[key]:
                errors["FAILED_PAGE_HAS_CHUNKS"].append(p["page_id"])
        if p["status"] == "partial" and not any(i["fallback"] != "none" for i in issues_by_page[key]):
            errors["PARTIAL_PAGE_WITHOUT_FALLBACK_ISSUE"].append(p["page_id"])
        if p["status"] in ("ok", "partial") and p.get("n_chars", 0) > 0 and not chunks_by_page[key]:
            errors["TEXT_PAGE_WITHOUT_CHUNKS"].append(p["page_id"])
        if p.get("text_coverage") is not None and p["text_coverage"] < 0.995:
            warns["TEXT_COVERAGE_BELOW_0.995"].append(p["page_id"])

    # 5 markdown <-> chunks
    md_cache = {}
    for c in R["chunks"]:
        did = c["doc_id"]
        if did not in md_cache:
            f = shard / "markdown" / f"{did}.md"
            raw = f.read_text(encoding="utf-8") if f.exists() else None
            md_cache[did] = (raw, _ws(raw), {ln.strip() for ln in raw.splitlines()}) if raw is not None else (None, None, None)
        md, wmd, md_lines = md_cache[did]
        if md is None:
            errors["MARKDOWN_MISSING"].append(did)
            continue
        if c["content_type"] in ("product_variant", "validated_fact"):
            continue                                           # structured / manually validated record; own validation
        if c.get("table_format") in ("record", "conditions"):
            for ln in c["text"].splitlines():
                ln = ln.strip()
                if not ln or ln.startswith("Table row ") or (ln.startswith("**") and _ws(ln) in wmd):
                    continue
                if ln.startswith("- ") and ": " in ln:
                    cands = [ln[i + 2:] for i in range(len(ln)) if ln.startswith(": ", i)]
                    if not any(_ws(v) in wmd for v in cands):
                        errors["TABLE_RECORD_VALUE_NOT_IN_MARKDOWN"].append(c["chunk_id"])
                        break
                elif _ws(ln) not in wmd:
                    errors["TABLE_RECORD_VALUE_NOT_IN_MARKDOWN"].append(c["chunk_id"])
                    break
        elif c["content_type"] == "table":
            if any(ln.strip() and ln.strip() not in md_lines for ln in c["text"].splitlines()):
                errors["TABLE_CHUNK_NOT_IN_MARKDOWN"].append(c["chunk_id"])
        elif _ws(c["text"]) not in wmd:
            errors["TEXT_CHUNK_NOT_IN_MARKDOWN"].append(c["chunk_id"])

    tstat = {t["table_id"]: t["verification_status"] for t in R["tables"]}
    for c in R["chunks"]:
        if c["verification_status"] == "verified" and any(tstat.get(t) != "verified" for t in c.get("table_ids", [])):
            errors["CHUNK_VERIFIED_BUT_TABLE_NOT"].append(c["chunk_id"])
        if "\x02" in c["text"]:
            errors["CONTROL_CHAR_IN_TEXT"].append(c["chunk_id"])

    # 6 tables: verified only with full independent cell agreement
    for t in R["tables"]:
        v = t.get("verification", {})
        native = v.get("method") == "native_structured_cells"          # xlsx/docx/pptx cells read directly
        if t["verification_status"] == "verified" and not t.get("header_rows"):
            errors["TABLE_VERIFIED_WITHOUT_HEADER"].append(t["table_id"])
        if t["verification_status"] == "verified" and not native and not (v.get("cells_compared_with_pdfium", 0) > 0
                                                          and v.get("cells_agree") == v.get("cells_compared_with_pdfium")):
            errors["TABLE_VERIFIED_WITHOUT_EVIDENCE"].append(t["table_id"])
        if len({len(r) for r in t["rows"]}) > 1:
            warns["TABLE_RAGGED_ROWS"].append(t["table_id"])

    # 7 source files
    if dataset is not None:
        for did, d in docs.items():
            f = dataset / d["file_path"]
            if not f.exists():
                errors["SOURCE_FILE_MISSING"].append(did)
            elif check_hash:
                h = hashlib.sha256(f.read_bytes()).hexdigest()
                if h != d["sha256"]:
                    errors["SOURCE_HASH_MISMATCH"].append(did)

    stats = {
        "documents": len(docs), "pages": len(R["pages"]), "chunks": len(R["chunks"]), "tables": len(R["tables"]),
        "images_useful": len(R["images"]), "issues": len(R["issues"]),
        "page_status": dict(Counter(p["status"] for p in R["pages"])),
        "chunk_status": dict(Counter(c["verification_status"] for c in R["chunks"])),
        "chunk_content_type": dict(Counter(c["content_type"] for c in R["chunks"])),
        "table_status": dict(Counter(t["verification_status"] for t in R["tables"])),
        "issue_codes": dict(Counter(i["code"] for i in R["issues"])),
        "chunk_tokens": _desc([c["tokens"] for c in R["chunks"]]),
        "text_coverage": _desc([p["text_coverage"] for p in R["pages"] if p.get("text_coverage") is not None]),
        "chunks_with_products": sum(1 for c in R["chunks"] if c["products"]),
        "chunks_with_product_candidates": sum(1 for c in R["chunks"] if c.get("product_candidates")),
        "docs_with_date": sum(1 for d in docs.values() if d.get("date")),
        "docs_with_version": sum(1 for d in docs.values() if d.get("version")),
        "docs_title_source": dict(Counter(d.get("doc_title_source") for d in docs.values())),
        "docs_version_source": dict(Counter((d.get("version_source") or "none").split(" ")[0] for d in docs.values())),
        "docs_doc_type_rule": dict(Counter(d.get("doc_type_rule") for d in docs.values())),
        "table_roles": dict(Counter(t.get("table_role") for t in R["tables"])),
        "tables_with_header_detected": sum(1 for t in R["tables"] if t.get("header_rows")),
        "tables_with_units_in_header": sum(1 for t in R["tables"] if any(c.get("unit_raw") for c in t.get("columns", []))),
        "doc_types": dict(Counter(d.get("doc_type") for d in docs.values())),
        "chunk_languages": dict(Counter(c["language"] for c in R["chunks"])),
        "pages_with_printed_candidate": sum(1 for p in R["pages"] if p.get("printed_page")),
        "pages_with_pdf_label": sum(1 for p in R["pages"] if p.get("pdf_page_label")),
        "table_cells_compared": sum(t["verification"]["cells_compared_with_pdfium"] for t in R["tables"]),
        "table_cells_agree": sum(t["verification"]["cells_agree"] for t in R["tables"]),
    }
    return {"ok": not errors, "errors": {k: v for k, v in errors.items()}, "warnings": {k: v for k, v in warns.items()},
            "error_counts": {k: len(v) for k, v in errors.items()}, "warning_counts": {k: len(v) for k, v in warns.items()},
            "stats": stats}


def _desc(v):
    v = sorted(x for x in v if x is not None)
    if not v:
        return {"n": 0}
    return {"n": len(v), "min": v[0], "median": v[len(v) // 2], "max": v[-1], "mean": round(sum(v) / len(v), 4)}
