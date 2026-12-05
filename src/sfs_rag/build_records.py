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
PAGE_KINDS = {"pdf_text", "ocr_text", "slide"}  # page text the answer step can show in full (see answer.group_pages)
CATEGORY_PRIORITY = {  # which copy wins when identical text appears in several documents
    "product_sheets": 0, "catalogues": 1, "application_recommendations": 2, "technical_assessments": 3,
    "declarations_of_performance": 4, "technical_updates": 5,
}
# Older document sets replaced by current ones: ranked lower and marked as older in the answer context.
OUTDATED_FOLDERS = (
    "FR Infos/2017/2017_001_Flat Roof Catalogue version 02_2017",  # replaced by the Flachdach-Katalog 2025
    "FR Infos/2017/2017_004_Basic documents for ETA 2017",  # 2017 ETA drafts, replaced by ETA 23-0859 (v2 2026)
)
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
    for d in docs.values():
        if any(d["source_path"].startswith(prefix) for prefix in OUTDATED_FOLDERS):
            d["superseded"] = True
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


def make_record(*, rid, src, doc, kind, page, locator, text, language, trust, matchers, extra_products=(), part=None):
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
        "part": part,
        "locator": locator,
        "citation": f"{title}, {where}",
        "products": products,
        "material_numbers": material_numbers(text),
        "trust": trust,
        "superseded": bool(doc.get("superseded")),
        "text": text,
        "embed_text": f"{title} | {where}\n{text}",
    }

MATERIAL_NAMES = {  # material group -> names in DE / EN / FR / IT, so a list record matches questions in any language
    "carbon steel": "Kohlenstoffstahl / carbon steel / acier au carbone / acciaio al carbonio",
    "stainless steel": "Edelstahl / stainless steel / acier inoxydable / acciaio inox",
    "polyamide": "Polyamid / polyamide / polyamide / poliammide",
    "polypropylene": "Polypropylen / polypropylene / polypropylène / polipropilene",
}

MARKS = {"•", "●", "■", "✓", "✔", "x", "X"}
TABLE_CONTEXT_CHARS = 6000  # = answer.group_pages(table_chars): longest table text shown to the answer model
VALUE_RE = re.compile(r"^(?:[\d\s.,×x/+–-]+|yes\*?|no\*?|ja\*?|nein\*?|oui\*?|non\*?|sì\*?|si\*?)$", re.I)


def _dedup(seq):
    out = []
    for v in seq:
        if v and (not out or out[-1] != v):
            out.append(v)
    return out


def _spanning_header(row):
    vals = [v for v in row if v]
    if len(vals) < 2 or any(VALUE_RE.match(v) or v in MARKS for v in vals):
        return False
    return any(row[k] and row[k] == row[k + 1] for k in range(len(row) - 1))


def table_records(docs_by_path, matchers, skip_pages):
    """Records from the PDF tables rebuilt by sfs_rag.tables (artifacts/tables.jsonl).

    Per table: one record per row ("column header: value; ..."), the whole table (markdown, or one line per row
    for bullet matrices), and for bullet matrices one list per column and per row group (e.g. "Concrete
    substrate: DT-4,8, DT-6,3, ..."). Returns (records, {table_id: full table text}) - the answer step shows
    the whole table when any of its rows is retrieved. Pages in skip_pages already have structured rows.
    """
    if not config.TABLES.is_file():
        return [], {}
    records, full = [], {}
    for t in _jsonl(config.TABLES):
        if t["index"] < 0 or not t["grid"] or (t["file_path"], t["page"]) in skip_pages:
            continue
        doc = docs_by_path.get(t["file_path"])
        if doc is None:
            continue
        grid = [[c["t"] for c in row] for row in t["grid"]]
        hr = max(1, min(t.get("hr") or 1, len(grid) - 1))
        ncol = len(grid[0])
        # a further header row the table model missed: only text (no values), with one label spanning several
        # columns, e.g. Knauf "Requirement for pre-drilling of cover board" over all thickness columns
        while hr < len(grid) - 1 and _spanning_header(grid[hr]):
            hr += 1
        heads = [" / ".join(_dedup([grid[r][k] for r in range(hr)])) for k in range(ncol)]
        body = [list(row) for row in grid[hr:] if any(row)]
        if not body:
            continue
        # merged label cells (e.g. one "RP50n" for several sleeve lengths) come back only in their first row:
        # fill them down in the leading text columns, up to the first column holding values
        for k in range(ncol):
            vals = [r[k] for r in body if r[k]]
            if not vals or any(VALUE_RE.match(v) or v in MARKS for v in vals):
                break
            for i in range(1, len(body)):
                if not body[i][k] and any(body[i][k + 1:]):
                    body[i][k] = body[i - 1][k]
        cells = [v for row in body for v in row if v]
        bullets = sum(v in MARKS for v in cells) >= 0.3 * max(1, len(cells))
        tid = "t:" + hashlib.sha1(f"{t['file_path']}#{t['page']}#{t['index']}".encode()).hexdigest()[:12]
        page, where = t["page"], f"PDF page {t['page']}, table"

        def row_text(row):
            parts, marked = [], []
            for k, v in enumerate(row):
                if not v:
                    continue
                if v in MARKS:
                    marked.append(heads[k] or f"column {k + 1}")
                elif heads[k] and heads[k] != v:
                    parts.append(f"{heads[k]}: {v}")
                else:
                    parts.append(v)
            parts = _dedup(parts)
            if marked:
                parts.append("marked (•) for: " + "; ".join(marked))
            return "; ".join(parts)

        lines = [row_text(r) for r in body]
        if bullets:
            text_full = "\n".join(l for l in lines if l)
        else:
            md = ["| " + " | ".join(h or " " for h in heads) + " |", "|" + "---|" * ncol]
            md += ["| " + " | ".join(row) + " |" for row in body]
            text_full = "\n".join(md)
        # The answer model misreads wide markdown with empty cells and stacked headers (e.g. Knauf), so it gets
        # one self-describing line per row ("header: value; ...") whenever that fits; markdown otherwise.
        row_lines = "\n".join(l for l in lines if l)
        full[tid] = row_lines if bullets or len(row_lines) <= TABLE_CONTEXT_CHARS else text_full
        lang = detect_language(text_full)
        lang = lang if lang in config.KEEP_LANGUAGES else "UNKNOWN"

        def add(rid, kind, text, extra=()):
            rec = make_record(rid=rid, src="table", doc=doc, kind=kind, page=page, locator=where, text=text,
                              language=lang, trust="normal", matchers=matchers, extra_products=extra)
            rec["table_id"] = tid
            records.append(rec)

        for i, l in enumerate(lines):
            if l and len(l) >= 12:
                add(f"{tid}:r{i}", "table_row", l)
        # whole table, split into parts that repeat the header
        chunk, size, n = [], 0, 0
        head = "" if bullets else "\n".join(text_full.split("\n")[:2]) + "\n"
        rows_txt = text_full.split("\n") if bullets else text_full.split("\n")[2:]
        for l in rows_txt:
            if chunk and size + len(l) > 2500:
                add(f"{tid}:part{n}", "pdf_table", head + "\n".join(chunk)); n += 1; chunk, size = [], 0
            chunk.append(l); size += len(l) + 1
        if chunk:
            add(f"{tid}:part{n}", "pdf_table", head + "\n".join(chunk))
        if bullets:  # lists per column and per row group (first column)
            for k in range(ncol):
                rows_k = [r for r in body if r[k] in MARKS]
                if rows_k and heads[k]:
                    names = [" ".join(_dedup([v for v in r[:k] if v and v not in MARKS][-2:])) for r in rows_k]
                    add(f"{tid}:col{k}", "table_list", f"{heads[k]}: marked (•) for " + "; ".join(_dedup(names)))
            groups = collections.defaultdict(list)
            for r in body:
                labels = [v for v in r if v and v not in MARKS]
                if len(labels) >= 2:
                    groups[labels[0]].append(" ".join(_dedup(labels[1:3])))
            if len(groups) > 1:
                for g, items in groups.items():
                    add(f"{tid}:grp:{hashlib.sha1(g.encode()).hexdigest()[:6]}", "table_list",
                        f"{g}: " + "; ".join(_dedup(items)))
    return records, full

_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")
COMBINE_ROW_RE = re.compile(r"^Product code: ([^;]+?)\s*\+?\s*; Description: ")


def drop_duplicate_table_records(trecs, variant_matnos, stats):
    """Keep catalogue tables from crowding out the product sheets.

    1. A catalogue row whose article numbers all have a product-sheet row already (Sid's product_variant) adds
       nothing new: drop it.
    2. The DE, FR and IT catalogues repeat the same tables with translated headers: keep one copy per set of
       numbers and product codes (DE sorts first), list the others in also_in.
    """
    out, seen = [], {}
    for r in sorted(trecs, key=lambda r: (r["file_path"], r["page"] or 0, r["id"])):
        m = COMBINE_ROW_RE.match(r["text"]) if r["kind"] == "table_row" else None
        if m and r["category"] == "product_sheets":
            # "Products to combine with" tables repeat the same rows in ~30 product sheets: keep one row per
            # product code (the whole table of each sheet stays as a pdf_table record)
            sig = ("combine", norm_code(m.group(1)))
            if sig in seen:
                stats["table_row_dropped_combine_copy"] += 1
                continue
            seen[sig] = r
            out.append(r)
            continue
        if r["category"] != "catalogues" or r["kind"] not in ("table_row", "pdf_table"):
            out.append(r)
            continue
        if r["kind"] == "table_row" and r["material_numbers"] and set(r["material_numbers"]) <= variant_matnos:
            stats["table_row_dropped_in_product_sheet"] += 1
            continue
        nums = sorted(x.replace(",", ".") for x in _NUM_RE.findall(r["text"]))
        if len(nums) >= 3:
            sig = (r["kind"], tuple(nums), tuple(r["products"]))
            if sig in seen:
                seen[sig].setdefault("_also", []).append(r["citation"])
                stats["table_dropped_catalogue_copy"] += 1
                continue
            seen[sig] = r
        out.append(r)
    for r in out:
        if "_also" in r:
            r["table_also_in"] = r.pop("_also")[:5]
    return out


def material_list_records(docs_by_id, matchers):
    """One record per material (and per grade): every product whose product sheet states that material.

    Questions like "Which products are made of PP?" need all product sheets at once; single material rows are
    tiny and lose against long chunks that merely mention the material. derived_from keeps the source rows.
    """
    rows = list(_jsonl(config.SID_CORPUS / "materials.jsonl"))
    groups = collections.defaultdict(list)
    for m in rows:
        groups[(m["material_group"], None)].append(m)
        if m["grade"]:
            groups[(m["material_group"], m["grade"])].append(m)
    out = []
    for (group, grade), ms in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1] or "")):
        ms = sorted(ms, key=lambda m: m["family"])
        name = MATERIAL_NAMES.get(group, group) + (f", grade {grade}" if grade else "")
        items = "; ".join(f"{m['family']} ({m['source_label']})" for m in ms)
        text = (f"Products made of {group}{' ' + grade if grade else ''} ({name}), according to the Material "
                f"section of the SFS product sheets ({len(ms)} products): {items}. Only products with a product "
                f"sheet are listed.")
        doc = docs_by_id[ms[0]["document_id"]]
        rec = make_record(rid=f"agg:material:{group}:{grade or 'all'}".replace(" ", "_"), src="aggregate", doc=doc,
                          kind="material_list", page=None, locator="Material section of the product sheets",
                          text=text, language="EN", trust="normal", matchers=matchers,
                          extra_products=[m["family"] for m in ms])
        rec["title"] = "SFS product sheets, Material sections"
        rec["citation"] = "SFS product sheets (Material): " + ", ".join(m["family"] for m in ms[:12]) + \
            (", …" if len(ms) > 12 else "")
        rec["file_path"] = "aggregate/materials"
        rec["embed_text"] = f"{rec['title']}\n{text}"
        rec["derived_from"] = [m["chunk_id"] for m in ms]
        out.append(rec)
    return out


def main():
    config.ARTIFACTS.mkdir(parents=True, exist_ok=True)
    docs = load_documents()
    by_sha16 = {d["sha256"][:16]: d for d in docs.values()}
    matchers = product_matchers(config.SID_CORPUS / "products.jsonl")
    stats = collections.Counter()
    records = []
    pages = collections.defaultdict(list)  # (file, page) -> [(part, text)] in reading order, before any filtering

    # ---- 1. Sid's chunks (base) ----
    for c in tqdm(list(_jsonl(config.SID_CORPUS / "chunks.jsonl")), desc="sid chunks"):
        doc = docs.get(c["document_id"])
        if doc is None or doc["category"] == "dataset_terms":
            stats["skip_no_doc"] += 1
            continue
        text = (c.get("text") or "").strip()
        kind = c.get("kind")
        if kind in PAGE_KINDS and c.get("page") is not None and text:
            pages[(doc["source_path"], _int(c["page"]))].append((c.get("part") or 0, text))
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
            trust="ocr" if kind == "ocr_text" else "normal", matchers=matchers, extra_products=extra,
            part=c.get("part")))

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

    # ---- 3. tables rebuilt from the PDFs (sfs_rag.tables), except pages Sid already has as structured rows ----
    skip = {(r["file_path"], r["page"]) for r in records if r["kind"] == "product_variant"}
    trecs, table_text = table_records({d["source_path"]: d for d in docs.values()}, matchers, skip)
    variant_matnos = {m for r in records if r["kind"] == "product_variant" for m in r["material_numbers"]}
    trecs = drop_duplicate_table_records(trecs, variant_matnos, stats)
    records.extend(trecs)
    stats["table_records"] = len(trecs)
    stats["tables"] = len(table_text)
    with open(config.TABLE_TEXT, "w", encoding="utf-8") as f:
        for tid, text in sorted(table_text.items()):
            f.write(json.dumps({"table_id": tid, "text": text}, ensure_ascii=False) + "\n")

    # ---- 4. list records built from structured data (answers that need many documents at once) ----
    agg = material_list_records(docs, matchers)
    records.extend(agg)
    stats["aggregate_material_lists"] = len(agg)

    # ---- 5. collapse exact duplicates, keep the best-ranked copy ----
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

    with open(config.PAGES, "w", encoding="utf-8") as f:
        for (path, page), parts in sorted(pages.items()):
            parts.sort()
            f.write(json.dumps({"file_path": path, "page": page, "parts": [{"part": n, "text": t} for n, t in parts]},
                               ensure_ascii=False) + "\n")
    stats["pages_out"] = len(pages)

    stats["records_out"] = len(out)
    print(json.dumps(dict(sorted(stats.items())), indent=1))
    print("by category:", collections.Counter(r["category"] for r in out).most_common())
    print("by language:", collections.Counter(r["language"] for r in out).most_common())
    print("by src/trust:", collections.Counter((r["src"], r["trust"]) for r in out).most_common())
    print("with products:", sum(1 for r in out if r["products"]), "| with material numbers:",
          sum(1 for r in out if r["material_numbers"]))


if __name__ == "__main__":
    main()
