"""Build the retrieval index records from Sid's corpus (base) plus Kushal's usable OCR chunks.

Output: artifacts/records.jsonl, one record per retrievable unit, with a clean citation.
Deterministic: re-running on updated inputs yields the same ids for unchanged content, so the
embedding step only re-embeds new or changed records (see embed.py).

    python -m sfs_rag.build_records
"""
import ast
import collections
import hashlib
import json
import re
from pathlib import PurePosixPath

from tqdm import tqdm

from . import config
from .textutil import clean_title, code_pattern, detect_language, junk_ratio, material_numbers, norm_code

STRUCTURED_KINDS = {"product_variant", "product_material", "pull_through_test"}
CATEGORY_PRIORITY = {  # which copy wins when identical text appears in several documents
    "product_sheets": 0, "catalogues": 1, "application_recommendations": 2, "technical_assessments": 3,
    "declarations_of_performance": 4, "technical_updates": 5,
}
PLACEHOLDER_RE = re.compile(r"^\s*\[[^\]]*(no spoken|no narration|music)[^\]]*\]\s*$", re.I)


def _jsonl(path):
    with open(path, encoding="utf-8") as f:
        for line in f.read().split("\n"):
            if line.strip():
                yield json.loads(line)


def _aslist(v):
    if isinstance(v, list):
        return v
    if isinstance(v, str) and v.startswith("["):
        try:
            return ast.literal_eval(v)
        except (ValueError, SyntaxError):
            return []
    return []


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def load_documents():
    docs = {}
    for d in _jsonl(config.SID_CORPUS / "documents.jsonl"):
        d["product_codes"] = _aslist(d.get("product_codes"))
        docs[d["id"]] = d
    # superseded versions, e.g. 'ETA 23-0859-v1-2024-03-19' vs '...-v2-2026-04-14'
    groups = collections.defaultdict(list)
    for d in docs.values():
        m = re.match(r"^(.*?)-v(\d+)-\d{4}-\d{2}-\d{2}$", PurePosixPath(d["source_path"]).stem)
        if m:
            groups[(str(PurePosixPath(d["source_path"]).parent), m.group(1))].append((int(m.group(2)), d["id"]))
    for versions in groups.values():
        for _, did in sorted(versions)[:-1]:
            docs[did]["superseded"] = True
    return docs


def product_matchers(products_path):
    fams = set()
    for p in _jsonl(products_path):
        fams.add(p["code"])
        for v in _aslist(p.get("variants")):
            if isinstance(v, dict) and v.get("family"):
                fams.add(v["family"])
    fams = {f for f in fams if len(norm_code(f)) >= 3}
    # longest first so 'TIA-T25-6,3' is preferred over 'T25'
    return [(norm_code(f), code_pattern(f)) for f in sorted(fams, key=lambda x: -len(norm_code(x)))]


def tag_products(text, matchers):
    found = []
    for code, pat in matchers:
        if pat.search(text):
            found.append(code)
    return sorted(set(found))


def make_record(*, rid, src, doc, kind, page, locator, text, language, trust, matchers, extra_products=()):
    title = clean_title(doc["source_path"], doc["category"])
    where = f"p. {page}" if page else locator
    products = sorted(set(tag_products(text, matchers)) | {norm_code(c) for c in extra_products})
    return {
        "id": rid,
        "src": src,
        "doc_id": "d_" + doc["sha256"][:16],
        "file_path": doc["source_path"],
        "title": title,
        "category": doc["category"],
        "kind": kind,
        "language": language,
        "version": doc.get("revision_hint") if doc.get("revision_hint") not in (None, "None") else None,
        "page": page,
        "locator": locator,
        "citation": f"{title}, {where}",
        "products": products,
        "material_numbers": material_numbers(text),
        "trust": trust,
        "superseded": bool(doc.get("superseded")),
        "text": text,
        "embed_text": f"{title} | {where}\n{text}",
    }


def main():
    config.ARTIFACTS.mkdir(parents=True, exist_ok=True)
    docs = load_documents()
    by_sha16 = {d["sha256"][:16]: d for d in docs.values()}
    matchers = product_matchers(config.SID_CORPUS / "products.jsonl")
    stats = collections.Counter()
    records = []

    # ---- 1. Sid's chunks (base) ----
    for c in tqdm(list(_jsonl(config.SID_CORPUS / "chunks.jsonl")), desc="sid chunks"):
        doc = docs.get(c["document_id"])
        if doc is None or doc["category"] == "dataset_terms":
            stats["skip_no_doc"] += 1
            continue
        text = (c.get("text") or "").strip()
        kind = c.get("kind")
        if PLACEHOLDER_RE.match(text):
            stats["skip_placeholder"] += 1
            continue
        if kind not in STRUCTURED_KINDS and len(text) < 40:
            stats["skip_short"] += 1
            continue
        lang = "EN" if kind in STRUCTURED_KINDS else detect_language(text)
        if lang not in config.KEEP_LANGUAGES:
            stats[f"skip_lang_{lang}"] += 1
            continue
        extra = [p for p in doc["product_codes"]] if doc["category"] == "product_sheets" else []
        records.append(make_record(
            rid="s:" + c["id"], src="sid", doc=doc, kind=kind, page=_int(c.get("page")),
            locator=c.get("locator"), text=text, language=lang,
            trust="ocr" if kind == "ocr_text" else "normal", matchers=matchers, extra_products=extra))

    # ---- 2. Kushal's OCR chunks (supplement), filtered ----
    for path in config.KUSHAL_CHUNKS:
        for r in _jsonl(path):
            if not r.get("ocr"):
                continue
            stats["kushal_ocr_seen"] += 1
            text = (r.get("text") or "").strip()
            doc = by_sha16.get(r["doc_id"].removeprefix("d_"))
            if doc is None:
                stats["kushal_skip_no_doc"] += 1
                continue
            if len(text) < 50 or junk_ratio(text) > 0.4:
                stats["kushal_skip_junk"] += 1
                continue
            lang = detect_language(text)
            if lang not in config.KEEP_LANGUAGES:
                stats[f"kushal_skip_lang_{lang}"] += 1
                continue
            records.append(make_record(
                rid="k:" + r["chunk_id"], src="kushal_ocr", doc=doc, kind="ocr_text", page=_int(r.get("page")),
                locator=f"PDF page {r.get('page')} (OCR)", text=text, language=lang, trust="ocr", matchers=matchers))

    # ---- 3. collapse exact duplicates, keep the best-ranked copy ----
    def rank(rec):
        return (rec["trust"] != "normal", rec["superseded"], CATEGORY_PRIORITY.get(rec["category"], 9),
                rec["file_path"], rec["page"] or 0)

    groups = collections.defaultdict(list)
    for rec in records:
        key = hashlib.sha1(re.sub(r"\s+", " ", rec["text"]).strip().lower().encode()).hexdigest()
        groups[key].append(rec)
    out = []
    for key, grp in groups.items():
        grp.sort(key=rank)
        best = grp[0]
        best["text_hash"] = key
        best["also_in"] = [g["citation"] for g in grp[1:6]]
        best["dup_count"] = len(grp) - 1
        out.append(best)
        stats["dup_removed"] += len(grp) - 1
    out.sort(key=lambda r: r["id"])

    with open(config.RECORDS, "w", encoding="utf-8") as f:
        for rec in out:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    stats["records_out"] = len(out)
    print(json.dumps(dict(sorted(stats.items())), indent=1))
    print("by category:", collections.Counter(r["category"] for r in out).most_common())
    print("by language:", collections.Counter(r["language"] for r in out).most_common())
    print("by src/trust:", collections.Counter((r["src"], r["trust"]) for r in out).most_common())
    print("with products:", sum(1 for r in out if r["products"]), "| with material numbers:",
          sum(1 for r in out if r["material_numbers"]))


if __name__ == "__main__":
    main()
