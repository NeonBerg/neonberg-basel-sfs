"""NeonBerg KB command line.

  python -I src/data_processing/cli.py extract --categories D04 D08 D09 [--shard pdf_core] [--workers 3] [--force]
  python -I src/data_processing/cli.py verify  [--shard pdf_core] [--hash]
  python -I src/data_processing/cli.py review-sheet [--shard pdf_core] [--n-text 10]

Environment: SFS_DATASET_DIR (dataset root), SFS_PRIVATE_OUT (investigation output with private/inventory.csv),
SFS_KB_DIR (knowledge-base root, outside the repo). Console output is aggregate-only.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import time
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))

from data_processing.common.io import (assemble_shard, cached_doc_ids, read_jsonl, say,  # noqa: E402
                                       setup_private_logging, write_doc_cache)

REPO = SRC.parent


def _env(name: str) -> Path:
    v = os.environ.get(name)
    if not v:
        say(f"ERROR: set {name}")
        sys.exit(2)
    p = Path(v).resolve()
    if p == REPO or REPO in p.parents:
        say(f"ERROR: {name} must be outside the git repository")
        sys.exit(2)
    return p


def _worker_init(logdir: str):
    sys.path.insert(0, str(SRC))
    setup_private_logging(Path(logdir), "extract_worker")


def _extract_one(task: dict) -> dict:
    from data_processing.pdf_engine.engine import extract_document
    import logging
    t = time.perf_counter()
    try:
        res = extract_document(task["path"], sha256=task["sha256"], file_paths=task["file_paths"],
                               category=task["category"], owner_shard=task["shard"])
    except Exception as e:  # never lose the document: record a failed manifest + issue
        logging.getLogger("extract").exception("document failed %s", task["sha256"][:16])
        from data_processing.common.contract import SCHEMA_VERSION, doc_id
        did = doc_id(task["sha256"])
        res = {"manifest": [{"schema_version": SCHEMA_VERSION, "record_type": "document", "doc_id": did,
                             "sha256": task["sha256"], "file_path": sorted(task["file_paths"])[0],
                             "file_paths": sorted(task["file_paths"]), "category": task["category"],
                             "owner_shard": task["shard"], "pages": None, "verification_status": "failed"}],
               "pages": [], "chunks": [], "tables": [], "images": [],
               "issues": [{"schema_version": SCHEMA_VERSION, "record_type": "issue", "issue_id": "e_" + task["sha256"][:16],
                           "code": "DOC_OPEN_FAILED", "severity": "error", "doc_id": did, "page": None, "record_ids": [],
                           "detail": type(e).__name__, "fallback": "manual", "resolved": False}],
               "markdown": f"---\ndoc_id: {did}\nverification_status: failed\n---\n"}
    try:
        from data_processing.common.contract import doc_id as _d  # noqa
        import ctypes
        peak = None
        if os.name == "nt":
            class PMC(ctypes.Structure):
                _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong), ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t), ("a", ctypes.c_size_t), ("b", ctypes.c_size_t),
                            ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", ctypes.c_size_t), ("f", ctypes.c_size_t)]
            c = PMC()
            c.cb = ctypes.sizeof(PMC)
            k32 = ctypes.WinDLL("kernel32")
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            fn = k32.K32GetProcessMemoryInfo
            fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
            if fn(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
                peak = round(c.PeakWorkingSetSize / 2**20, 1)
    except Exception:
        peak = None
    res["_timing"] = {"seconds": round(time.perf_counter() - t, 3), "peak_rss_mb": peak}
    return res


def cmd_extract(a):
    dataset, private, kb = _env("SFS_DATASET_DIR"), _env("SFS_PRIVATE_OUT"), _env("SFS_KB_DIR")
    shard = kb / "shards" / a.shard
    shard.mkdir(parents=True, exist_ok=True)
    setup_private_logging(shard / "logs", "extract")
    with open(private / "private" / "inventory.csv", newline="", encoding="utf-8-sig") as f:
        inv = list(csv.DictReader(f))
    aliases = defaultdict(list)
    for r in inv:
        aliases[r["sha256"]].append(r["rel_path"])
    gold_sha = set()
    if a.gold:
        with open(private / "private" / "gold_sources.csv", newline="", encoding="utf-8-sig") as f:
            gold_sha = {r["sha256"] for r in csv.DictReader(f) if r["sha256"]}
    rows = [r for r in inv if r["format"].startswith("pdf") and (r["top_dir_label"] in set(a.categories) or r["sha256"] in gold_sha)]
    uniq = {}
    for r in sorted(rows, key=lambda r: r["rel_path"]):
        uniq.setdefault(r["sha256"], r)
    done = set() if a.force else cached_doc_ids(shard)
    only = set(json.loads(Path(a.doc_ids_file).read_text())) if a.doc_ids_file else None
    if only is not None:
        done = set()
    tasks = [{"path": str(dataset / r["rel_path"]), "sha256": h, "file_paths": sorted(aliases[h]),
              "category": r["top_dir_label"], "shard": a.shard}
             for h, r in sorted(uniq.items(), key=lambda kv: -int(kv[1]["size"]))
             if f"d_{h[:16]}" not in done and (only is None or f"d_{h[:16]}" in only)]
    ocr_store = {}
    if a.reuse_ocr and (shard / "ocr_store.json").exists():         # saved OCR results: merged again, no re-OCR
        from data_processing.ocr.recover import merge as ocr_merge
        ocr_store = json.loads((shard / "ocr_store.json").read_text(encoding="utf-8"))
    say(f"extract: {len(rows)} PDF files (categories {sorted(set(a.categories))}{' + gold sources' if a.gold else ''}), {len(uniq)} unique, "
        f"{len(uniq) - len(tasks)} cached, {len(tasks)} to process, {a.workers} workers")
    t0 = time.perf_counter()
    timings = []
    if tasks:
        ex = ProcessPoolExecutor(max_workers=a.workers, initializer=_worker_init, initargs=(str(shard / "logs"),))
        futs = {ex.submit(_extract_one, tk): tk for tk in tasks}
        pending, k = set(futs), 0
        while pending:
            fin, pending = wait(pending, timeout=a.stall_timeout, return_when=FIRST_COMPLETED)
            if not fin:
                say(f"STALL: nothing finished in {a.stall_timeout} s; finished documents are cached; rerun to resume")
                for p in list(getattr(ex, "_processes", {}).values()):
                    p.terminate()
                os._exit(3)
            for fu in fin:
                res = fu.result()
                did = res["manifest"][0]["doc_id"]
                timings.append({**res.pop("_timing"), "pages": res["manifest"][0].get("pages")})
                if did in ocr_store:
                    ocr_merge(res, ocr_store[did], a.ocr_engine)
                try:
                    write_doc_cache(shard, did, res)
                except Exception:
                    import logging
                    logging.getLogger("extract").exception("cache write failed %s", did)
                    say(f"  WARNING: cache write failed for one document (see logs); continuing")
                k += 1
                if k % 10 == 0 or k == len(tasks):
                    say(f"  {k}/{len(tasks)} documents, {time.perf_counter() - t0:.0f} s")
        ex.shutdown(wait=True)
    counts = assemble_shard(shard)
    wall = round(time.perf_counter() - t0, 2)
    pages = sum(t["pages"] or 0 for t in timings)
    run = {"shard": a.shard, "categories": sorted(set(a.categories)), "wall_seconds": wall, "workers": a.workers,
           "documents_processed": len(timings), "pages_processed": pages,
           "pages_per_second_wall": round(pages / wall, 2) if wall and pages else None,
           "doc_seconds": sorted(t["seconds"] for t in timings), "worker_peak_rss_mb_max": max((t["peak_rss_mb"] or 0) for t in timings) if timings else None,
           "record_counts": counts, "tokenizer": "chars4 (ceil(len/4)); configurable",
           "chunking": {"min_tokens": 512, "max_tokens": 768, "overlap_tokens": 80, "page_bounded": True},
           "bbox_convention": "PDF points, top-left origin relative to MediaBox: [x0, top, x1, bottom]",
           "libs": _libs()}
    (shard / "run.json").write_text(json.dumps(run, indent=2), encoding="utf-8")
    say(f"extract done: {len(timings)} documents, {pages} pages in {wall} s; records {counts}")


def _libs():
    from importlib.metadata import PackageNotFoundError, version
    out = {}
    for m in ("pypdfium2", "pdfplumber", "pdfminer.six", "langdetect"):
        try:
            out[m] = version(m)
        except PackageNotFoundError:
            out[m] = None
    return out


def cmd_verify(a):
    from data_processing.verify.checks import verify_shard
    kb = _env("SFS_KB_DIR")
    dataset = Path(os.environ["SFS_DATASET_DIR"]) if os.environ.get("SFS_DATASET_DIR") else None
    shard = kb / "shards" / a.shard
    rep = verify_shard(shard, dataset, check_hash=a.hash)
    (shard / "verify_report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    say(json.dumps({"ok": rep["ok"], "error_counts": rep["error_counts"], "warning_counts": rep["warning_counts"],
                    "stats": rep["stats"]}, indent=2))
    sys.exit(0 if rep["ok"] else 1)


def cmd_review_sheet(a):
    """Private CSV for local human verification against the original PDF (never printed)."""
    kb = _env("SFS_KB_DIR")
    shard = kb / "shards" / a.shard
    R = {k: read_jsonl(shard / f"{k}.jsonl") for k in ("manifest", "pages", "chunks", "tables", "issues")}
    docs = {d["doc_id"]: d for d in R["manifest"]}
    rng = random.Random(a.seed)
    rows = []

    def add(kind, did, page, rid, field, value, instruction):
        rows.append({"item_type": kind, "doc_id": did, "file_path": docs.get(did, {}).get("file_path"), "page": page,
                     "record_id": rid, "field": field, "extracted_value": value, "check": instruction,
                     "correct_y_n": "", "error_type": "", "notes": ""})

    for d in R["manifest"]:
        for fld in ("doc_title", "doc_type", "version", "date", "date_raw", "languages"):
            add("document", d["doc_id"], None, d["doc_id"], fld, json.dumps(d.get(fld), ensure_ascii=False),
                "Matches the document? null is correct only if the document does not state it.")
    # tables: all on gold pages, then unverified, then headers taken from above the grid, then a few others
    gold_pages = set()
    gpath = _env("SFS_PRIVATE_OUT") / "private" / "gold_sources.csv" if os.environ.get("SFS_PRIVATE_OUT") else None
    if gpath and gpath.exists():
        for g in csv.DictReader(open(gpath, newline="", encoding="utf-8-sig")):
            for p in (g["pages"] or "").split():
                if g["sha256"]:
                    gold_pages.add(("d_" + g["sha256"][:16], int(p)))
    picked, seen = [], set()

    def pick(cands, n, why):
        for t in cands:
            if len([1 for _, w in picked if w == why]) >= n:
                break
            if t["table_id"] not in seen:
                seen.add(t["table_id"])
                picked.append((t, why))
    tabs = list(R["tables"])
    rng.shuffle(tabs)
    pick([t for t in tabs if (t["doc_id"], t["page"]) in gold_pages], 999, "gold_page")
    pick([t for t in tabs if t["verification_status"] != "verified"], a.n_tables, "unverified")
    pick([t for t in tabs if t.get("header_source") == "above_table_text"], a.n_tables, "header_above_grid")
    pick([t for t in tabs if t.get("table_role") in ("defining", "reference")], a.n_tables // 2, "row_role")
    pick(tabs, a.n_tables // 2, "random")
    for t, why in picked:
        add(f"table:{why}", t["doc_id"], t["page"], t["table_id"], "markdown", t["markdown"],
            "Open the page: same rows/columns, header correct (header_source=" + str(t.get("header_source")) +
            "), every value in the right row and column, units/footnotes kept, row role (" + str(t.get("table_role")) + ") right?")
    text_chunks = [c for c in R["chunks"] if c["content_type"] == "text"]
    for c in rng.sample(text_chunks, min(a.n_text, len(text_chunks))):
        add("text_chunk", c["doc_id"], c["page"], c["chunk_id"], "text", c["text"],
            "Text complete and in reading order for this part of the page? section correct?")
        add("text_chunk", c["doc_id"], c["page"], c["chunk_id"], "products", json.dumps(c["products"] + ["|candidates:"] + c.get("product_candidates", []), ensure_ascii=False),
            "Are 'products' real product identifiers on this page? Candidates: any real ones missed?")
    partial = [p for p in R["pages"] if p["status"] == "partial"]
    for p in rng.sample(partial, min(a.n_partial, len(partial))):
        add("partial_page", p["doc_id"], p["page"], p["page_id"], "n_chars/n_paths/image_coverage",
            f"{p['n_chars']} / {p['n_paths']} / {p['image_coverage']}",
            "Flagged PAGE_TEXT_SPARSE: is there visible content (text drawn as outlines, drawings, tables) that the "
            "extracted text lacks? Would OCR recover useful text?")
    for p in R["pages"]:
        if p["status"] == "failed":
            add("failed_page", p["doc_id"], p["page"], p["page_id"], "page_class", p["page_class"],
                "Does the page really lack usable text? What does it contain (signature, drawing, scan)?")
        if p.get("printed_page"):
            add("printed_page", p["doc_id"], p["page"], p["page_id"], "printed_page", p["printed_page"],
                "Is this the number printed on the physical page?")
    out = shard / "review" / "pilot_review.csv"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["item_type"])
        w.writeheader()
        w.writerows(rows)
    say(f"review sheet: {len(rows)} items ({sum(1 for r in rows if r['item_type'].startswith('table'))} tables, "
        f"{sum(1 for r in rows if r['item_type']=='text_chunk')//2} text chunks, "
        f"{sum(1 for r in rows if r['item_type']=='failed_page')} failed pages, "
        f"{sum(1 for r in rows if r['item_type']=='partial_page')} partial pages, "
        f"{sum(1 for r in rows if r['item_type']=='printed_page')} printed-page items) -> <shard>/review/pilot_review.csv")


TRAINING_FILES = ["SFS_training_set_10.jsonl"]          # only these carry 'Source of truth'; the test set is never read
_PAGES_RE = None


def _norm_tokens(s: str) -> list[str]:
    import re
    return [t for t in re.split(r"[^0-9a-zà-ÿ]+", (s or "").lower()) if len(t) >= 2]


def cmd_select_gold(a):
    """Map training-set 'Source of truth' entries to dataset files (private CSV; console prints counts only).
    A manual private CSV (columns rel_path,pages) from the team's review document is merged when present."""
    import re
    private = _env("SFS_PRIVATE_OUT")
    with open(private / "private" / "inventory.csv", newline="", encoding="utf-8-sig") as f:
        inv = [r for r in csv.DictReader(f) if r["is_disclaimer"] != "True"]
    stems = [(r, set(_norm_tokens(Path(r["name"]).stem))) for r in inv]
    page_re = re.compile(r"(?:p\.|pp\.|page|pages|seite|seiten|s\.|pag\.?|pagina|pages?)\s*(\d{1,4})(?:\s*[-–]\s*(\d{1,4}))?",
                         re.IGNORECASE)
    rows, n_q, n_src = [], 0, 0
    for fname in TRAINING_FILES:
        if "test" in fname.lower():
            raise SystemExit("refusing to read the held-out test set")
        for line in open(REPO / "practice_set" / fname, encoding="utf-8"):
            q = json.loads(line)
            n_q += 1
            src = q.get("Source of truth") or ""
            for part in [s for s in re.split(r"[;\n]+", src) if s.strip()]:
                n_src += 1
                toks = set(_norm_tokens(part))
                best, score = None, 0.0
                for r, st in stems:
                    if not st:
                        continue
                    sc = len(st & toks) / len(st)
                    if sc > score or (sc == score and best and r["format"].startswith("pdf") and not best["format"].startswith("pdf")):
                        best, score = r, sc
                pages = []
                for m in page_re.finditer(part):
                    lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
                    pages += list(range(lo, min(hi, lo + 50) + 1))
                rows.append({"question_id": q.get("ID"), "source_part": part.strip(),
                             "rel_path": best["rel_path"] if best and score >= a.min_score else "",
                             "sha256": best["sha256"] if best and score >= a.min_score else "",
                             "top_dir_label": best["top_dir_label"] if best and score >= a.min_score else "",
                             "match_score": round(score, 2), "pages": " ".join(map(str, pages)), "origin": "training_set"})
    manual = private / "private" / "gold_sources_manual.csv"
    n_manual = 0
    if manual.exists():
        by_path = {r["rel_path"]: r for r in inv}
        for r in csv.DictReader(open(manual, newline="", encoding="utf-8-sig")):
            hit = by_path.get(r.get("rel_path", "").strip())
            rows.append({"question_id": r.get("question_id", ""), "source_part": "manual", "rel_path": hit["rel_path"] if hit else "",
                         "sha256": hit["sha256"] if hit else "", "top_dir_label": hit["top_dir_label"] if hit else "",
                         "match_score": 1.0 if hit else 0.0, "pages": r.get("pages", ""), "origin": "manual"})
            n_manual += 1
    out = private / "private" / "gold_sources.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    matched = [r for r in rows if r["rel_path"]]
    from collections import Counter
    say(f"select-gold: {n_q} training questions, {n_src} source references, {n_manual} manual rows -> "
        f"{len(matched)} matched (score >= {a.min_score}), {len(rows) - len(matched)} unmatched; "
        f"{len({r['sha256'] for r in matched})} unique files; with page numbers: {sum(1 for r in matched if r['pages'])}; "
        f"by category: {dict(Counter(r['top_dir_label'] for r in matched))}; formats: "
        f"{dict(Counter(Path(r['rel_path']).suffix.lower() for r in matched))}; match scores: "
        f"{sorted(r['match_score'] for r in rows)} -> private/gold_sources.csv (check it locally)")


def cmd_gold_check(a):
    """Completeness of gold pages in a shard + numeric must-have facts found on those pages (counts only)."""
    import re
    from collections import Counter
    private, kb = _env("SFS_PRIVATE_OUT"), _env("SFS_KB_DIR")
    shard = kb / "shards" / a.shard
    gold = [r for r in csv.DictReader(open(private / "private" / "gold_sources.csv", newline="", encoding="utf-8-sig")) if r["sha256"]]
    pages = {(p["doc_id"], p["page"]): p for p in read_jsonl(shard / "pages.jsonl")}
    chunks = read_jsonl(shard / "chunks.jsonl")
    tables = {t["table_id"]: t for t in read_jsonl(shard / "tables.jsonl")}
    by_page = defaultdict(list)
    for c in chunks:
        by_page[(c["doc_id"], c["page"])].append(c)
    must = {}
    for line in open(REPO / "practice_set" / TRAINING_FILES[0], encoding="utf-8"):
        q = json.loads(line)
        must[q.get("ID")] = q.get("Must-have facts") or ""
    num = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")

    def nums(s):
        return {x.replace(",", ".") for x in num.findall(s or "")}

    stat, detail = Counter(), []
    for g in gold:
        did = "d_" + g["sha256"][:16]
        pg = [int(x) for x in g["pages"].split()] or []
        if not any(k[0] == did for k in pages):
            stat["gold_docs_not_in_shard"] += 1
            detail.append({**{k: g[k] for k in ("question_id", "rel_path")}, "page": "", "status": "doc_not_extracted"})
            continue
        if not pg:
            stat["gold_refs_without_page"] += 1
        need = nums(must.get(g["question_id"], ""))
        for p in pg:
            rec = pages.get((did, p))
            st = rec["status"] if rec else "page_out_of_range"
            stat[f"gold_pages_{st}"] += 1
            cs = by_page.get((did, p), [])
            have = set().union(*(nums(c["text"]) for c in cs)) if cs else set()
            found = need & have
            tstat = [tables[t]["verification_status"] for c in cs for t in c.get("table_ids", []) if t in tables]
            stat["gold_pages_with_tables"] += bool(tstat)
            stat["gold_tables_unverified"] += sum(1 for s in tstat if s != "verified")
            stat["musthave_numbers_total"] += len(need)
            stat["musthave_numbers_found_on_page"] += len(found)
            detail.append({"question_id": g["question_id"], "rel_path": g["rel_path"], "page": p, "status": st,
                           "n_chars": rec["n_chars"] if rec else "", "coverage": rec.get("text_coverage") if rec else "",
                           "chunks": len(cs), "tables": len(tstat), "tables_unverified": sum(1 for s in tstat if s != "verified"),
                           "musthave_numbers": " ".join(sorted(need)), "found": " ".join(sorted(found)),
                           "issues": " ".join(rec.get("warnings", [])) if rec else ""})
    out = shard / "review" / "gold_check.csv"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=sorted({k for d in detail for k in d}))
        w.writeheader()
        w.writerows(detail)
    say("gold-check: " + json.dumps(dict(sorted(stat.items()))) + " -> <shard>/review/gold_check.csv")


OFFICE_FORMATS = {"ooxml_xlsx": "xlsx", "ooxml_docx": "docx", "ooxml_pptx": "pptx"}


def cmd_extract_office(a):
    """xlsx/docx/pptx/txt/srt -> shard (sequential; few files). Disclaimer excluded. Aggregate console output."""
    import re
    from collections import Counter
    from data_processing.office.extract import extract_office
    dataset, private, kb = _env("SFS_DATASET_DIR"), _env("SFS_PRIVATE_OUT"), _env("SFS_KB_DIR")
    shard = kb / "shards" / a.shard
    shard.mkdir(parents=True, exist_ok=True)
    setup_private_logging(shard / "logs", "extract_office")
    inv = list(csv.DictReader(open(private / "private" / "inventory.csv", newline="", encoding="utf-8-sig")))
    aliases = defaultdict(list)
    for r in inv:
        aliases[r["sha256"]].append(r["rel_path"])

    def fmt_of(r):
        if r["format"] in OFFICE_FORMATS:
            return OFFICE_FORMATS[r["format"]]
        if r["format"].startswith("text_utf8"):
            return "srt" if r["rel_path"].lower().endswith(".srt") else "txt"
        return None
    uniq = {}
    for r in sorted(inv, key=lambda r: r["rel_path"]):
        if r["is_disclaimer"] != "True" and fmt_of(r):
            uniq.setdefault(r["sha256"], r)
    done = set() if a.force else cached_doc_ids(shard)
    results, t0 = {}, time.perf_counter()
    for h, r in uniq.items():
        did = f"d_{h[:16]}"
        if did in done:
            results[did] = (fmt_of(r), json.loads((shard / "_cache" / f"{did}.json").read_text(encoding="utf-8")))
            continue
        res = extract_office(str(dataset / r["rel_path"]), sha256=h, file_paths=sorted(aliases[h]),
                             category=r["top_dir_label"], owner_shard=a.shard, fmt=fmt_of(r))
        results[did] = (fmt_of(r), res)
    # plain-text transcripts duplicating an SRT -> alternate source of that SRT (not indexed twice)
    def alnum(res):
        return Counter(re.sub(r"\[\d{1,2}:\d{2}:\d{2}\]", "", "".join(c["text"] for c in res["chunks"])).lower()
                       .replace(" ", "")) if res["chunks"] else Counter()
    srts = {d: alnum(res) for d, (f, res) in results.items() if f == "srt"}
    folded = 0
    for d, (f, res) in list(results.items()):
        if f != "txt" or not res["chunks"]:
            continue
        ct = Counter({k: v for k, v in alnum(res).items() if k.isalnum()})
        tot = sum(ct.values())
        best = max(((sum(min(v, s[k]) for k, v in ct.items()) / tot if tot else 0, sd) for sd, s in srts.items()), default=(0, None))
        if best[0] >= 0.9:
            m = results[best[1]][1]["manifest"][0]
            alt = m.setdefault("alternate_sources", [])
            if not any(x["sha256"] == res["manifest"][0]["sha256"] for x in alt):
                alt.append({"file_path": res["manifest"][0]["file_path"], "sha256": res["manifest"][0]["sha256"],
                            "format": "txt", "relation": "same_transcript_plain_text", "char_coverage": round(best[0], 4)})
            del results[d]
            (shard / "_cache" / f"{d}.json").unlink(missing_ok=True)
            folded += 1
    for d, (f, res) in results.items():
        write_doc_cache(shard, d, res)
    counts = assemble_shard(shard)
    from collections import Counter as C
    say(f"extract-office: {len(uniq)} unique files {dict(C(fmt_of(r) for r in uniq.values()))}; "
        f"{folded} plain-text transcripts folded into SRT; {round(time.perf_counter() - t0, 1)} s; records {counts}")


def cmd_ocr(a):
    """Targeted OCR on flagged pages of a PDF shard (parallel per document; aggregate console output)."""
    from collections import Counter
    from data_processing.ocr.recover import merge, ocr_pages, plan, tesseract_version
    dataset, kb = _env("SFS_DATASET_DIR"), _env("SFS_KB_DIR")
    shard = kb / "shards" / a.shard
    setup_private_logging(shard / "logs", "ocr")
    engine = tesseract_version(a.tesseract)
    tasks = []
    for f in sorted((shard / "_cache").glob("*.json")):
        res = json.loads(f.read_text(encoding="utf-8"))
        need = plan(res)
        if need:
            tasks.append({"doc_id": f.stem, "path": str(dataset / res["manifest"][0]["file_path"]), "pages": need,
                          "exe": a.tesseract, "tessdata": a.tessdata})
    say(f"ocr: {engine}; {len(tasks)} documents, {sum(len(t['pages']) for t in tasks)} pages, {a.workers} workers")
    t0, tot, k = time.perf_counter(), Counter(), 0
    with ProcessPoolExecutor(max_workers=a.workers, initializer=_worker_init, initargs=(str(shard / "logs"),)) as ex:
        futs = [ex.submit(ocr_pages, t) for t in sorted(tasks, key=lambda t: -len(t["pages"]))]
        pending = set(futs)
        while pending:
            fin, pending = wait(pending, timeout=a.stall_timeout, return_when=FIRST_COMPLETED)
            if not fin:
                say("STALL in OCR; finished documents are cached; rerun to resume")
                os._exit(3)
            for fu in fin:
                r = fu.result()
                p = shard / "_cache" / f"{r['doc_id']}.json"
                res = json.loads(p.read_text(encoding="utf-8"))
                tot.update(merge(res, r["pages"], engine))
                write_doc_cache(shard, r["doc_id"], res)
                k += 1
                if k % 20 == 0 or k == len(tasks):
                    say(f"  {k}/{len(tasks)} documents, {time.perf_counter() - t0:.0f} s")
    counts = assemble_shard(shard)
    say(f"ocr done in {time.perf_counter() - t0:.0f} s: {dict(tot)}; records {counts}")


DEV_FILES = ["SFS_training_set_10.jsonl", "SFS_extra_training_set_10.jsonl"]   # the 20 permitted questions; never the test set


def cmd_dev_coverage(a):
    """For each permitted development question: are the answer's numbers/product codes present in the KB, on one page,
    and (training set) on the referenced gold page? Private CSV; console prints aggregates only."""
    import re
    from collections import Counter
    from data_processing.common.contract import find_products, product_key
    private, kb = _env("SFS_PRIVATE_OUT"), _env("SFS_KB_DIR")
    num_re = re.compile(r"(?<![\w.,])\d+(?:[.,'’ ]\d+)*(?![\w])")

    def variants(tok):
        t = tok.strip()
        out = {t.replace(",", ".")}
        if re.fullmatch(r"\d{1,3}(?:[ '’.]\d{3})+(?:,\d+)?", t):           # thousands separators
            out.add(re.sub(r"[ '’.]", "", t).replace(",", "."))
        out.add(re.sub(r"[ '’]", "", t).replace(",", "."))
        return out

    def exact_nums(s):
        return {x.replace(",", ".") for x in re.findall(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])", s or "")}

    def all_nums(s):
        v = set()
        for t in num_re.findall(s or ""):
            v |= variants(t)
            v |= {x.replace(",", ".") for x in re.split(r"[ '’]", t) if x}
        return v

    page_txt = defaultdict(list)
    ocr_pages = set()
    for s in a.shards:
        for c in read_jsonl(kb / "shards" / s / "chunks.jsonl"):
            page_txt[(c["doc_id"], c["page"])].append(c["text"])
            if c.get("ocr"):
                ocr_pages.add((c["doc_id"], c["page"]))
    P_exact = {k: exact_nums(" ".join(v)) for k, v in page_txt.items()}
    P_all = {k: all_nums(" ".join(v)) for k, v in page_txt.items()}
    P_codes = {k: {product_key(x) for x in sum(find_products(" ".join(v)), [])} for k, v in page_txt.items()}
    gold = defaultdict(list)
    gp = private / "private" / "gold_sources.csv"
    if gp.exists():
        for g in csv.DictReader(open(gp, newline="", encoding="utf-8-sig")):
            if g["sha256"]:
                gold[g["question_id"]] += [("d_" + g["sha256"][:16], int(p)) for p in g["pages"].split()]
    rows, agg, miss = [], Counter(), Counter()
    for fname in DEV_FILES:
        if "test" in fname.lower():
            raise SystemExit("refusing to read the held-out test set")
        for line in open(REPO / "practice_set" / fname, encoding="utf-8"):
            q = json.loads(line)
            facts = q.get("Must-have facts") or q.get("Reviewed answer") or q.get("Expected answer") or ""
            need_n = {n for n in exact_nums(facts) if len(n.replace(".", "")) >= 2}
            need_c = {product_key(x) for x in sum(find_products(facts), [])}
            need = len(need_n) + len(need_c)
            agg["questions"] += 1
            if not need:
                agg["questions_without_checkable_facts"] += 1
                rows.append({"question_id": q.get("ID"), "set": fname, "facts": 0})
                continue
            best, bscore = None, -1
            for k in page_txt:
                sc = len(need_n & P_exact[k]) + len(need_c & P_codes[k])
                if sc > bscore:
                    best, bscore = k, sc
            corpus_n = set().union(*(need_n & s for s in P_all.values()))
            corpus_c = set().union(*(need_c & s for s in P_codes.values()))
            frac_page, frac_corpus = bscore / need, (len(corpus_n) + len(corpus_c)) / need
            agg["facts_total"] += need
            agg["facts_found_in_corpus"] += len(corpus_n) + len(corpus_c)
            agg["questions_all_facts_on_one_page"] += bscore == need
            agg["questions_all_facts_in_corpus"] += frac_corpus == 1
            agg["best_page_is_ocr"] += best in ocr_pages
            gold_pages = gold.get(q.get("ID"), [])
            missing_gold = []
            if gold_pages:
                on_gold = set().union(*(P_exact.get(g, set()) for g in gold_pages))
                for n in sorted(need_n - on_gold):
                    gdocs = {g[0] for g in gold_pages}
                    if any(n in P_all.get(g, set()) for g in gold_pages):
                        why = "on_gold_page_other_format"
                    elif any(n in P_exact[k] for k in P_exact if k[0] in gdocs):
                        why = "other_page_same_doc"
                    elif any(n in s for s in P_all.values()):
                        why = "other_document"
                    else:
                        why = "not_in_kb_text"
                    miss[why] += 1
                    missing_gold.append(f"{n}:{why}")
            rows.append({"question_id": q.get("ID"), "set": fname, "facts": need, "best_doc": best[0], "best_page": best[1],
                         "best_page_score": bscore, "frac_best_page": round(frac_page, 3), "frac_corpus": round(frac_corpus, 3),
                         "best_page_is_ocr": best in ocr_pages,
                         "gold_pages": " ".join(f"{d}:{p}" for d, p in gold_pages),
                         "best_is_gold": best in gold_pages, "gold_numbers_missing": " ".join(missing_gold),
                         "numbers_not_in_corpus": " ".join(sorted(need_n - corpus_n)),
                         "codes_not_in_corpus": " ".join(sorted(need_c - corpus_c))})
            agg["best_page_is_gold"] += best in gold_pages
    out = kb / "shards" / "pdf_core" / "review" / "dev_coverage.csv"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=sorted({k for r in rows for k in r}))
        w.writeheader()
        w.writerows(rows)
    say("dev-coverage: " + json.dumps(dict(agg)) + "; gold must-have numbers not on gold page: " + json.dumps(dict(miss))
        + "; per-question corpus coverage: " + json.dumps(sorted(r.get("frac_corpus", -1) for r in rows))
        + " -> <shard>/review/dev_coverage.csv")


def cmd_extract_images(a):
    """Standalone image metadata -> <kb>/shards/<shard>/images.jsonl (aggregate console output)."""
    from collections import Counter
    from data_processing.common.io import write_jsonl
    from data_processing.images.standalone import image_record
    dataset, private, kb = _env("SFS_DATASET_DIR"), _env("SFS_PRIVATE_OUT"), _env("SFS_KB_DIR")
    shard = kb / "shards" / a.shard
    shard.mkdir(parents=True, exist_ok=True)
    index = defaultdict(set)                       # product_key -> doc_ids (strict + candidates) from text shards
    for s in a.product_shards:
        for c in read_jsonl(kb / "shards" / s / "chunks.jsonl"):
            from data_processing.common.contract import product_key
            for x in (c.get("products") or []) + (c.get("product_candidates") or []):
                index[product_key(x)].add(c["doc_id"])
    inv = list(csv.DictReader(open(private / "private" / "inventory.csv", newline="", encoding="utf-8-sig")))
    groups = defaultdict(list)
    for r in inv:
        if r["format"] in ("jpeg", "png", "tiff", "webp"):
            groups[r["sha256"]].append(r)
    recs = [image_record(dataset / rs[0]["rel_path"], [r["rel_path"] for r in rs], h, rs[0]["top_dir_label"], index)
            for h, rs in sorted(groups.items())]
    write_jsonl(shard / "images.jsonl", recs)
    say(f"extract-images: {len(recs)} unique images ({sum(len(v) for v in groups.values())} files); "
        f"status {dict(Counter(r['verification_status'] for r in recs))}; with product association "
        f"{sum(1 for r in recs if r['product_associations'])}; evidence {dict(Counter(a['evidence'] for r in recs for a in r['product_associations']))}; "
        f"with EXIF date {sum(1 for r in recs if r['exif_datetime'])}")


def cmd_export(a):
    from data_processing.export import cmd_export as run
    run(a, _env("SFS_KB_DIR"), REPO)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--categories", nargs="*", default=[])
    e.add_argument("--gold", action="store_true", help="also extract all PDF files listed in private/gold_sources.csv")
    e.add_argument("--shard", default="pdf_core")
    e.add_argument("--workers", type=int, default=3)
    e.add_argument("--force", action="store_true", help="re-extract cached documents")
    e.add_argument("--stall-timeout", type=int, default=900)
    e.add_argument("--doc-ids-file", help="JSON list of doc_ids to re-extract (targeted rerun; others stay cached)")
    e.add_argument("--reuse-ocr", action="store_true", help="merge saved OCR results (<shard>/ocr_store.json) again")
    e.add_argument("--ocr-engine", default="tesseract v5.4.0.20240606")
    v = sub.add_parser("verify")
    v.add_argument("--shard", default="pdf_core")
    v.add_argument("--hash", action="store_true", help="also re-hash source files")
    r = sub.add_parser("review-sheet")
    r.add_argument("--shard", default="pdf_core")
    r.add_argument("--n-text", type=int, default=10)
    r.add_argument("--n-partial", type=int, default=8)
    r.add_argument("--n-tables", type=int, default=8, help="per stratum (gold-page tables are always all included)")
    r.add_argument("--seed", type=int, default=7)
    s = sub.add_parser("select-gold")
    s.add_argument("--min-score", type=float, default=0.6)
    g = sub.add_parser("gold-check")
    g.add_argument("--shard", default="pdf_core")
    o = sub.add_parser("extract-office")
    o.add_argument("--shard", default="office")
    o.add_argument("--force", action="store_true")
    q = sub.add_parser("ocr", help="targeted Tesseract OCR on partial/failed/garbled pages (TESSDATA_PREFIX for languages)")
    q.add_argument("--shard", default="pdf_core")
    q.add_argument("--workers", type=int, default=8)
    q.add_argument("--tesseract", default=os.environ.get("TESSERACT_EXE", "C:/Program Files/Tesseract-OCR/tesseract.exe"))
    q.add_argument("--tessdata", default=os.environ.get("TESSDATA_PREFIX", ""))
    q.add_argument("--stall-timeout", type=int, default=1800)
    im = sub.add_parser("extract-images")
    im.add_argument("--shard", default="images")
    im.add_argument("--product-shards", nargs="+", default=["pdf_core", "office"])
    dv = sub.add_parser("dev-coverage", help="fact coverage for the 20 permitted development questions")
    dv.add_argument("--shards", nargs="+", default=["pdf_core", "office"])
    x = sub.add_parser("export", help="publishable merged export (organizer-approved JSON/JSONL/Markdown)")
    x.add_argument("--shards", nargs="+", default=["pdf_core"])
    x.add_argument("--out", default="verified-corpus")
    a = ap.parse_args()
    {"extract": cmd_extract, "verify": cmd_verify, "review-sheet": cmd_review_sheet, "select-gold": cmd_select_gold,
     "gold-check": cmd_gold_check, "export": cmd_export, "extract-office": cmd_extract_office, "ocr": cmd_ocr, "extract-images": cmd_extract_images, "dev-coverage": cmd_dev_coverage}[a.cmd](a)


if __name__ == "__main__":
    main()
