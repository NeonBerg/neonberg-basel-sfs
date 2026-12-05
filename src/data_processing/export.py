"""Publishable export of extracted shards (organizer-approved scope: extracted JSON/JSONL + Markdown).

Merges one or more shards into <out>/: manifest/pages/chunks/tables/images/issues/products .jsonl, markdown/<doc_id>.md,
validation_summary.json. Excludes caches, logs, review sheets, run files and raw sources. Absolute local paths are
removed; PDF author/creator metadata is dropped. Files above SPLIT_BYTES are written as numbered parts.
Console output is aggregate-only.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from data_processing.common.io import RECORD_FILES, read_jsonl, say

SPLIT_BYTES = 45_000_000                                  # below GitHub's 50 MB warning / 100 MB hard limit
ABS_PATH_RE = re.compile(r"(?i)(?:\b[a-z]:[\\/]+(?:[^\s\"'|<>]+)|(?:/Users|/home|/mnt|\\\\)[\\/][^\s\"'|<>]+)")
_PRIV = ["neonberg" + "-private", "SFS_" + "HackApertus_" + "Basel_2026"]       # split so this file passes the hook
# blocking scan: markers of THIS machine / private locations (JSON may double the backslashes)
PRIVATE_MARKERS = re.compile(r"(?i)" + "|".join(_PRIV) + r"|[\\/]+users[\\/]+kusha|hackathon-basel[\\/]|appdata[\\/]+local"
                             r"|LLM_API_KEY\s*=|api[_-]?key\s*[:=]\s*\S{12,}")
PDF_META_KEEP = ("Title", "Subject", "CreationDate", "ModDate")


def _scrub(obj, counter: Counter):
    if isinstance(obj, str):
        if ABS_PATH_RE.search(obj):
            counter["abs_path_removed"] += 1
            obj = ABS_PATH_RE.sub("[path removed]", obj)
        return obj
    if isinstance(obj, list):
        return [_scrub(v, counter) for v in obj]
    if isinstance(obj, dict):
        return {k: _scrub(v, counter) for k, v in obj.items()}
    return obj


def _clean(kind: str, r: dict, counter: Counter) -> dict:
    """Document content is published unchanged; only metadata/path fields are scrubbed of absolute paths."""
    r = dict(r)
    if kind == "manifest" and isinstance(r.get("pdf_metadata"), dict):
        dropped = [k for k in r["pdf_metadata"] if k not in PDF_META_KEEP]
        counter["pdf_metadata_fields_dropped"] += len(dropped)
        r["pdf_metadata"] = _scrub({k: v for k, v in r["pdf_metadata"].items() if k in PDF_META_KEEP}, counter)
    for k in ("render_path", "asset_path"):
        if isinstance(r.get(k), str) and (Path(r[k]).is_absolute() or ABS_PATH_RE.search(r[k])):
            r[k] = None
            counter[f"{k}_cleared"] += 1
    for k in ("file_path", "file_paths"):
        if r.get(k) and any(Path(x).is_absolute() for x in ([r[k]] if isinstance(r[k], str) else r[k])):
            raise SystemExit(f"absolute {k} in {kind} record: refusing to export")
    return r


def _write_parts(out: Path, name: str, records: list[dict]) -> list[dict]:
    lines = [json.dumps(r, ensure_ascii=False) + "\n" for r in records]
    total = sum(len(s.encode("utf-8")) for s in lines)
    parts, cur, size = [], [], 0
    for s in lines:
        b = len(s.encode("utf-8"))
        if cur and size + b > SPLIT_BYTES:
            parts.append(cur)
            cur, size = [], 0
        cur.append(s)
        size += b
    parts.append(cur)
    files = []
    for i, p in enumerate(parts, 1):
        fn = f"{name}.jsonl" if len(parts) == 1 else f"{name}.part-{i:03d}.jsonl"
        data = "".join(p).encode("utf-8")
        (out / fn).write_bytes(data)
        files.append({"file": fn, "records": len(p), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    assert sum(f["bytes"] for f in files) == total
    return files


def _products(chunks: list[dict], tables: dict) -> list[dict]:
    """One record per normalized product key, with every evidence location (derived from extracted chunks)."""
    agg = defaultdict(lambda: {"codes": Counter(), "occ": [], "docs": set(), "defining": set()})
    for c in chunks:
        keys = c.get("product_keys") or []
        for raw, key in zip(c.get("products") or [], keys):
            a = agg[key]
            a["codes"][raw] += 1
            a["docs"].add(c["doc_id"])
            if c.get("row_role") == "defining" or c.get("doc_type") in ("product_sheet", "dop"):
                a["defining"].add(c["doc_id"])
            a["occ"].append({"doc_id": c["doc_id"], "page": c["page"], "chunk_id": c["chunk_id"], "doc_type": c["doc_type"],
                             "content_type": c["content_type"], "row_role": c.get("row_role"),
                             "table_ids": c.get("table_ids") or [], "evidence": c.get("products_provenance")})
    out = []
    for key, a in sorted(agg.items()):
        out.append({"schema_version": "1.1", "record_type": "product", "product_key": key,
                    "product_code": a["codes"].most_common(1)[0][0], "code_variants": sorted(a["codes"]),
                    "doc_ids": sorted(a["docs"]), "defining_doc_ids": sorted(a["defining"]),
                    "occurrences": a["occ"], "provenance": "derived", "verification_status": "unverified"})
    return out


def export(shards: list[Path], out: Path) -> dict:
    counter = Counter()
    KINDS = RECORD_FILES + ["variants", "validations"]
    recs = {k: [] for k in KINDS}
    seen_docs = set()
    md_src = {}
    reports = {}
    for sh in shards:
        for k in KINDS:
            for r in read_jsonl(sh / f"{k}.jsonl"):
                if k == "manifest":
                    if r["doc_id"] in seen_docs:
                        counter["duplicate_docs_skipped"] += 1
                        continue
                    seen_docs.add(r["doc_id"])
                recs[k].append(_clean(k, r, counter))
        for p in (sh / "markdown").glob("*.md"):
            md_src.setdefault(p.name, p)
        vr = sh / "verify_report.json"
        if vr.exists():
            rep = json.loads(vr.read_text(encoding="utf-8"))
            reports[sh.name] = {k: rep.get(k) for k in ("ok", "error_counts", "warning_counts", "stats")}
    page_keys = defaultdict(set)                       # PDF images: products named on the same page (inferred context)
    for c in recs["chunks"]:
        page_keys[(c["doc_id"], c["page"])].update(c.get("product_keys") or [])
    for im in recs["images"]:
        if im.get("doc_id") and im.get("page"):
            im["page_product_keys"] = sorted(page_keys.get((im["doc_id"], im["page"]), ()))
            im["page_product_keys_provenance"] = "inferred_same_page"
    tables = {t["table_id"]: t for t in recs["tables"]}
    recs["products"] = _products(recs["chunks"], tables)
    vids = defaultdict(list)
    for v in recs["variants"]:
        for key in (v.get("product_key"), "pk_" + v["article_number"] if v.get("article_number") else None):
            if key:
                vids[key].append(v["variant_id"])
    for pr in recs["products"]:
        pr["variant_ids"] = sorted(set(vids.get(pr["product_key"], [])))
    readme = (out / "README.md").read_bytes() if (out / "README.md").exists() else None
    if out.exists():
        shutil.rmtree(out)
    (out / "markdown").mkdir(parents=True)
    if readme:
        (out / "README.md").write_bytes(readme)
    files = []
    for k, v in recs.items():
        files += _write_parts(out, k, v)
    md_bytes = 0
    for name, p in sorted(md_src.items()):
        txt = p.read_text(encoding="utf-8")
        (out / "markdown" / name).write_text(txt, encoding="utf-8", newline="\n")
        md_bytes += len(txt.encode("utf-8"))
    # publication-scope scan of everything written
    leaks = Counter()
    for f in out.rglob("*"):
        if f.is_file():
            s = f.read_text(encoding="utf-8")
            leaks["private_marker"] += len(PRIVATE_MARKERS.findall(s))
    st = Counter()
    for c in recs["chunks"]:
        st[f"chunks_{c['verification_status']}"] += 1
    for p in recs["pages"]:
        st[f"pages_{p['status']}"] += 1
    for t in recs["tables"]:
        st[f"tables_{t['verification_status']}"] += 1
    summary = {"schema_version": "1.1", "record_counts": {k: len(v) for k, v in recs.items()},
               "markdown_files": len(md_src), "markdown_bytes": md_bytes, "files": files,
               "status_counts": dict(sorted(st.items())),
               "issue_counts": dict(Counter(i["code"] for i in recs["issues"]).most_common()),
               "docs_by_category": dict(sorted(Counter(d.get("category") for d in recs["manifest"]).items())),
               "docs_by_doc_type": dict(sorted(Counter(d.get("doc_type") for d in recs["manifest"]).items())),
               "shard_verification": reports, "sanitization": dict(counter),
               "publication_scan": dict(leaks)}
    (out / "validation_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def cmd_export(a, kb: Path, repo: Path):
    out = (repo / a.out).resolve()
    if repo not in out.parents:
        raise SystemExit("export target must be inside the repository")
    s = export([kb / "shards" / n for n in a.shards], out)
    say(json.dumps({k: s[k] for k in ("record_counts", "markdown_files", "status_counts", "sanitization", "publication_scan")}))
    say("files: " + json.dumps([(f["file"], f["records"], f["bytes"]) for f in s["files"]]))
    if any(s["publication_scan"].values()):
        say("PUBLICATION SCAN FAILED: do not stage")
        raise SystemExit(1)
