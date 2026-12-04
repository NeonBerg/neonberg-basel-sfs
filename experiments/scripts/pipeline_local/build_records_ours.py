"""Adapter: our verified-corpus (feature/data-retrieval) -> Nitish's retrieval record schema (sfs_rag.build_records).
Nitish's code is imported unchanged (make_record, tag_products, PLACEHOLDER_RE, CATEGORY_PRIORITY, STRUCTURED_KINDS,
detect_language, junk_ratio, norm_code, code_pattern, material_numbers); only the input side is ours.

  python build_records_ours.py <verified-corpus dir> <out dir> --mode e2|e3 [--no-validated-facts]

E2: verified, non-OCR chunks (+ chunks a reviewer approved as printed via validations.jsonl), validated_fact chunks,
    product variants rebuilt from variants.jsonl with only validated fields. Unverified native chunks and OCR excluded.
E3: E2 + our OCR chunks with Nitish's baseline filters (len >= 50, junk_ratio <= 0.4, DE/EN/FR/IT/UNKNOWN) and trust 'ocr'.
Tables: tables.part-* are not indexed separately (every table is already represented by its table chunks).
Console output: counts only."""
import argparse
import collections
import glob
import hashlib
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath

WT = Path(os.environ["SFS_PIPELINE_REPO"])                                 # worktree of feature/pipeline
sys.path.insert(0, str(WT / "src"))
from sfs_rag import config  # noqa: E402
from sfs_rag.build_records import CATEGORY_PRIORITY, PLACEHOLDER_RE, STRUCTURED_KINDS, make_record  # noqa: E402
from sfs_rag.textutil import code_pattern, detect_language, junk_ratio, norm_code  # noqa: E402

# Our D-codes (top-level dataset folders) -> Nitish's / Sid's category names (PIPELINE.md folder table).
CATEGORY = {"D01": "catalogues", "D02": "declarations_of_performance", "D03": "environmental_declarations",
            "D04": "technical_assessments", "D05": "fm_certificates", "D06": "images", "D07": "technical_updates",
            "D08": "application_recommendations", "D09": "contacts", "D10": "operating_instructions",
            "D11": "design_references", "D12": "product_sheets", "D13": "design_references", "D14": "warranties",
            "D15": "test_data"}
D07_BY_DOCTYPE = {"transcript": "training_transcripts", "excel": "test_data"}   # FR Info attachments
CODE_IN_NAME = re.compile(r"(?<![A-Za-z0-9])([A-Z]{1,6}(?:/[A-Z]{1,4})?-[A-Z0-9][A-Za-z0-9,.\-×x/]*)")


def jl(path):
    with open(path, encoding="utf-8") as f:
        for line in f.read().split("\n"):
            if line.strip():
                yield json.loads(line)


def category(m):
    if m["category"] == "D07" and m["doc_type"] in D07_BY_DOCTYPE:
        return D07_BY_DOCTYPE[m["doc_type"]]
    return CATEGORY.get(m["category"], "other")


def locator_text(loc, page):
    k = loc.get("kind")
    rng = lambda: f"{loc['from']}–{loc['to']}" if "from" in loc else ""
    if k == "pdf_page":
        return f"PDF page {page}"
    if k == "xlsx_sheet":
        return f"Sheet '{loc.get('sheet')}', {loc.get('range') or rng()}"
    if k == "pptx_slide":
        return f"Slide {loc['slide']}" if "slide" in loc else f"Slides {rng()}"
    if k == "docx_blocks":
        return f"Document body, block {loc['block']}" if "block" in loc else f"Document body, blocks {rng()}"
    if k == "srt_cues":
        return rng()
    if k == "txt_lines":
        return f"Lines {rng()}"
    return k or ""


def superseded_docs(man):
    """Nitish's rule from load_documents(), applied to our file paths."""
    groups = collections.defaultdict(list)
    for m in man.values():
        mm = re.match(r"^(.*?)-v(\d+)-\d{4}-\d{2}-\d{2}$", PurePosixPath(m["file_path"]).stem)
        if mm:
            groups[(str(PurePosixPath(m["file_path"]).parent), mm.group(1))].append((int(mm.group(2)), m["doc_id"]))
    return {did for v in groups.values() for _, did in sorted(v)[:-1]}


def vocabulary(V, man):
    """Product family codes from OUR data: variant families/codes, alphanumeric product codes, product-sheet file names."""
    fams, sheet_codes = set(), collections.defaultdict(set)
    for v in jl(V / "variants.jsonl"):
        for x in (v.get("family"), re.sub(r"[×x]\d+[A-Za-z\-]*$", "", v.get("product_code") or "")):
            if x:
                fams.add(x)
    for p in jl(V / "products.jsonl"):
        if re.search(r"[A-Za-z]", p["product_code"]) and re.search(r"\d", p["product_code"]):
            fams.add(p["product_code"])
    for m in man.values():
        if category(m) == "product_sheets":
            for c in CODE_IN_NAME.findall(PurePosixPath(m["file_path"]).stem.replace("_", " ")):
                c = c.rstrip(".,-")
                sheet_codes[m["doc_id"]].add(c)
                fams.add(c)
    fams = {f for f in fams if len(norm_code(f)) >= 3}
    matchers = [(norm_code(f), code_pattern(f)) for f in sorted(fams, key=lambda x: -len(norm_code(x)))]
    return matchers, sheet_codes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus")
    ap.add_argument("out")
    ap.add_argument("--mode", choices=["e2", "e3"], required=True)
    ap.add_argument("--no-validated-facts", action="store_true")
    a = ap.parse_args()
    V, out = Path(a.corpus), Path(a.out)
    man = {m["doc_id"]: m for m in jl(V / "manifest.jsonl")}
    sup = superseded_docs(man)
    matchers, sheet_codes = vocabulary(V, man)
    overlay = list(jl(V / "validations.jsonl"))
    approved = {o["target_id"] for o in overlay if o["status"] == "verified_manual"}
    suppressed = {o["target_id"] for o in overlay if o["status"] == "superseded_by_manual_correction"}
    st = collections.Counter()
    st["vocabulary_codes"] = len(matchers)

    def doc(m):
        return {"source_path": m["file_path"], "category": category(m), "sha256": m["sha256"],
                "revision_hint": m.get("version"), "superseded": m["doc_id"] in sup}

    def extra(rec, c, m, verification):
        rec.update({"doc_type": m["doc_type"], "our_category": m["category"], "date": m.get("date"),
                    "language_source_field": c.get("language"), "verification_status": verification,
                    "ocr": bool(c.get("ocr")), "provenance": c.get("provenance"), "content_type": c.get("content_type"),
                    "table_format": c.get("table_format"), "source_chunk_id": c.get("chunk_id"),
                    "our_product_keys": c.get("product_keys") or [], "evidence_origin": c.get("evidence_origin")})
        return rec

    records = []
    for f in sorted(glob.glob(str(V / "chunks.part-*.jsonl"))):
        for c in jl(f):
            st["chunks_seen"] += 1
            ct, ver, ocr = c["content_type"], c["verification_status"], bool(c.get("ocr"))
            m = man.get(c["doc_id"])
            if m is None:
                st["skip_no_manifest"] += 1
                continue
            if ct == "product_variant":
                st["skip_variant_chunk_rebuilt_from_variants_jsonl"] += 1
                continue
            if c["chunk_id"] in suppressed or set(c.get("table_ids") or []) & suppressed:
                st["skip_superseded_by_manual_correction"] += 1
                continue
            if ct == "validated_fact" and a.no_validated_facts:
                st["skip_validated_fact_ablation"] += 1
                continue
            if ocr:
                if a.mode == "e2":
                    st["skip_ocr_e2"] += 1
                    continue
            elif ver != "verified" and c["chunk_id"] not in approved and not (set(c.get("table_ids") or []) & approved):
                st[f"skip_unverified_{ct}"] += 1
                continue
            text = (c.get("text") or "").strip()
            if PLACEHOLDER_RE.match(text):
                st["skip_placeholder"] += 1
                continue
            if ocr:
                st["ocr_seen"] += 1
                if len(text) < 50 or junk_ratio(text) > 0.4:
                    st["skip_ocr_junk"] += 1
                    continue
            elif len(text) < 40:
                st["skip_short"] += 1
                continue
            lang = detect_language(text)
            if lang not in config.KEEP_LANGUAGES:
                st[("skip_ocr_lang_" if ocr else "skip_lang_") + lang] += 1
                continue
            is_pdf = c["locator"].get("kind") == "pdf_page"
            page = c["page"] if is_pdf else None
            loc = locator_text(c["locator"], c["page"]) + (" (OCR)" if ocr else "")
            d = doc(m)
            extra_p = sheet_codes.get(c["doc_id"], set()) | set(c.get("products") or [])
            kind = "ocr_text" if ocr else ct
            rec = make_record(rid="o:" + c["chunk_id"], src="ours_ocr" if ocr else "ours", doc=d, kind=kind, page=page,
                              locator=loc, text=text, language=lang, trust="ocr" if ocr else "normal",
                              matchers=matchers, extra_products=sorted(extra_p))
            records.append(extra(rec, c, m, "unverified" if ocr else ("verified_manual" if c["chunk_id"] in approved else ver)))
            st[f"kept_{kind}"] += 1

    # product variants: only validated fields (article on page; length if in the article's row; pack only if in the row)
    for v in jl(V / "variants.jsonl"):
        m = man.get(v["doc_id"])
        val = v["validation"]
        if m is None or not val.get("article_on_page"):
            st["skip_variant_unvalidated"] += 1
            continue
        code = v.get("product_code") or v.get("family") or ""
        parts = [f"Product variant {code}: article number {v['article_number']}"]
        fields = ["article_number"]
        if v.get("length_mm") is not None and val.get("length_in_row"):
            parts.append(f"length {v['length_mm']:g} mm")
            fields.append("length_mm")
        if v.get("pack_quantity") is not None and v.get("pack_association") == "row":
            parts.append(f"packaging quantity {v['pack_quantity']:g} pieces")
            fields.append("pack_quantity")
        else:
            st["variant_pack_omitted_unconfirmed"] += v.get("pack_quantity") is not None
        text = "; ".join(parts) + "."
        rec = make_record(rid="o:" + v["variant_id"], src="ours", doc=doc(m), kind="product_variant", page=v["page"],
                          locator=f"PDF page {v['page']}", text=text, language="EN", trust="normal", matchers=matchers,
                          extra_products=[code] if code else [])
        rec = extra(rec, {"provenance": v.get("provenance"), "content_type": "product_variant",
                          "evidence_origin": v.get("evidence_origin"), "chunk_id": v["variant_id"]}, m, "verified_fields")
        rec["verified_fields"] = fields
        records.append(rec)
        st["kept_product_variant"] += 1

    # Nitish's duplicate collapse (same key and rank order)
    def rank(r):
        return (r["trust"] != "normal", r["superseded"], CATEGORY_PRIORITY.get(r["category"], 9), r["file_path"], r["page"] or 0)
    groups = collections.defaultdict(list)
    for r in records:
        groups[hashlib.sha1(re.sub(r"\s+", " ", r["text"]).strip().lower().encode()).hexdigest()].append(r)
    final = []
    for key, g in groups.items():
        g.sort(key=rank)
        best = g[0]
        best["text_hash"] = key
        best["also_in"] = [x["citation"] for x in g[1:6]]
        best["dup_count"] = len(g) - 1
        final.append(best)
        st["dup_removed"] += len(g) - 1
    final.sort(key=lambda r: r["id"])
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "records.jsonl", "w", encoding="utf-8") as f:
        for r in final:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    st["records_out"] = len(final)
    print(json.dumps(dict(sorted(st.items())), indent=1))
    print("by category:", collections.Counter(r["category"] for r in final).most_common())
    print("by language:", collections.Counter(r["language"] for r in final).most_common())
    print("by kind/trust:", collections.Counter((r["kind"], r["trust"]) for r in final).most_common())
    print("with products:", sum(1 for r in final if r["products"]), "| with material numbers:",
          sum(1 for r in final if r["material_numbers"]), "| superseded:", sum(r["superseded"] for r in final),
          "| office (page None):", sum(r["page"] is None for r in final))


if __name__ == "__main__":
    main()
