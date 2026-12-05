"""Pass 1 — complete non-content inventory of the SFS dataset.

Per file: size, depth, extension, sniffed format (magic bytes / OOXML parts),
SHA-256, basic integrity (PDF %%EOF, JPEG EOI, ZIP CRC), language token in name.

Private outputs:  private/inventory.csv, private/dir_map.csv, private/duplicates.csv,
                  private/name_versions.csv
Public output:    public/pass1_summary.json  (aggregates; top-level dirs as D01..Dnn)

Usage:
  python -I src/data_processing/investigation/pass1_inventory.py --dataset <root> --out <private_out>
"""
from __future__ import annotations

import hashlib
import re
import sys
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (LANG_TOKEN, Timer, base_parser, counter, describe, err_name, file_id,  # noqa: E402
                    histogram, peak_rss_mb, rel_posix, resolve_paths, say, setup_private_logging,
                    write_csv, write_private_json, write_public_json)

DISCLAIMER = "DISCLAIMER_READ_FIRST.txt"


def sniff(path: Path, size: int) -> tuple[str, str]:
    """Return (format, integrity). Reads only signatures / structural markers."""
    with open(path, "rb") as f:
        head = f.read(8192)
        tail = b""
        if size > 0:
            f.seek(max(0, size - 2048))
            tail = f.read()
    if head.startswith(b"%PDF-") or b"%PDF-" in head[:1024]:
        fmt = "pdf" if head.startswith(b"%PDF-") else "pdf_with_leading_bytes"
        return fmt, "ok" if b"%%EOF" in tail else "pdf_eof_marker_missing"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg", "ok" if tail.rstrip(b"\x00").endswith(b"\xff\xd9") else "jpeg_eoi_missing"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "ok"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif", "ok"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff", "ok"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp", "ok"
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "ole_legacy_office", "ok"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                bad = z.testzip()
            if "[Content_Types].xml" in names:
                if any(n.startswith("word/") for n in names):
                    fmt = "ooxml_docx"
                elif any(n.startswith("xl/") for n in names):
                    fmt = "ooxml_xlsx"
                elif any(n.startswith("ppt/") for n in names):
                    fmt = "ooxml_pptx"
                else:
                    fmt = "ooxml_other"
            else:
                fmt = "zip"
            return fmt, "ok" if bad is None else "zip_crc_error"
        except zipfile.BadZipFile:
            return "zip", "zip_unreadable"
    if size == 0:
        return "empty", "empty"
    # text?
    if size <= 50_000_000:
        data = open(path, "rb").read()
        if data.startswith(b"\xef\xbb\xbf"):
            try:
                data[3:].decode("utf-8")
                return "text_utf8_bom", "ok"
            except UnicodeDecodeError:
                return "text_utf8_bom", "decode_error"
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return "text_utf16", "ok"
        if b"\x00" not in data[:65536]:
            try:
                data.decode("utf-8")
                return "text_utf8", "ok"
            except UnicodeDecodeError:
                try:
                    data.decode("cp1252")
                    return "text_cp1252_or_latin", "ok"
                except UnicodeDecodeError:
                    pass
    return "unknown_binary", "unknown"


EXPECTED = {
    ".pdf": {"pdf", "pdf_with_leading_bytes"}, ".jpg": {"jpeg"}, ".jpeg": {"jpeg"}, ".png": {"png"},
    ".docx": {"ooxml_docx"}, ".xlsx": {"ooxml_xlsx"}, ".pptx": {"ooxml_pptx"},
    ".txt": {"text_utf8", "text_utf8_bom", "text_utf16", "text_cp1252_or_latin"},
    ".srt": {"text_utf8", "text_utf8_bom", "text_utf16", "text_cp1252_or_latin"},
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    args = base_parser(__doc__).parse_args()
    dataset, out, priv, pub = resolve_paths(args)
    log = setup_private_logging(priv, "pass1")
    t = Timer()

    files = sorted(p for p in dataset.rglob("*") if p.is_file())
    dirs = sorted(p for p in dataset.rglob("*") if p.is_dir())
    top_dirs = sorted(p.name for p in dataset.iterdir() if p.is_dir())
    dmap = {name: f"D{i+1:02d}" for i, name in enumerate(top_dirs)}
    say(f"pass1: {len(files)} files, {len(dirs)} directories, {len(top_dirs)} top-level directories")

    rows = []
    for i, p in enumerate(files, 1):
        rel = rel_posix(p, dataset)
        parts = rel.split("/")
        st = p.stat()
        rec = {
            "file_id": file_id(rel), "rel_path": rel, "name": p.name,
            "top_dir": parts[0] if len(parts) > 1 else "",
            "top_dir_label": dmap.get(parts[0], "ROOT") if len(parts) > 1 else "ROOT",
            "depth": len(parts) - 1, "ext": p.suffix.lower(), "size": st.st_size,
            "mtime_utc": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds"),
            "is_disclaimer": p.name == DISCLAIMER and len(parts) == 1,
            "name_lang_token": "",
        }
        m = LANG_TOKEN.search(p.stem)
        if m:
            rec["name_lang_token"] = m.group(1).lower()
        try:
            rec["sha256"] = sha256(p)
            rec["format"], rec["integrity"] = sniff(p, st.st_size)
            rec["read_error"] = ""
        except Exception as e:  # unreadable
            log.exception("read failed: %s", rel)
            rec.update(sha256="", format="unreadable", integrity="unreadable", read_error=err_name(e))
        rec["ext_matches_format"] = rec["format"] in EXPECTED.get(rec["ext"], {rec["format"]})
        rows.append(rec)
        if i % 100 == 0:
            say(f"  hashed {i}/{len(files)}")

    write_csv(priv / "inventory.csv", rows)
    write_csv(priv / "dir_map.csv", [{"label": v, "top_dir": k} for k, v in dmap.items()])

    # duplicates
    by_hash = defaultdict(list)
    for r in rows:
        if r["sha256"]:
            by_hash[r["sha256"]].append(r)
    dup_groups = {h: g for h, g in by_hash.items() if len(g) > 1}
    dup_rows = []
    for gi, (h, g) in enumerate(sorted(dup_groups.items()), 1):
        for r in g:
            dup_rows.append({"group": gi, "sha256": h, "rel_path": r["rel_path"], "size": r["size"]})
    write_csv(priv / "duplicates.csv", dup_rows)

    # same basename, different content (possible versions) and language-variant name groups
    by_name = defaultdict(set)
    for r in rows:
        by_name[r["name"].lower()].add(r["sha256"])
    same_name_diff = {n: hs for n, hs in by_name.items() if len(hs) > 1}

    lang_groups = defaultdict(set)
    for r in rows:
        if r["name_lang_token"]:
            stem = Path(r["name"]).stem
            key = (r["ext"], LANG_TOKEN.sub("<L>", stem).lower())
            lang_groups[key].add(r["name_lang_token"])
    multi_lang = {k: v for k, v in lang_groups.items() if len(v) > 1}
    write_csv(priv / "name_versions.csv",
              [{"kind": "same_name_different_content", "key": n, "variants": len(hs)} for n, hs in same_name_diff.items()]
              + [{"kind": "language_variant_group", "key": f"{k[1]}{k[0]}", "variants": ",".join(sorted(v))}
                 for k, v in multi_lang.items()])

    # aggregates
    content = [r for r in rows if not r["is_disclaimer"]]
    by_top = defaultdict(list)
    for r in content:
        by_top[r["top_dir_label"]].append(r)
    dir_depths = [len(rel_posix(d, dataset).split("/")) for d in dirs]
    empty_dirs = sum(1 for d in dirs if not any(d.iterdir()))
    dirs_with_files = {str(Path(r["rel_path"]).parent) for r in rows}

    summary = {
        "scope": "corpus-wide measurement (all files)",
        "totals": {"files": len(rows), "content_files_excl_disclaimer": len(content),
                   "directories": len(dirs), "top_level_directories": len(top_dirs),
                   "files_at_root": sum(1 for r in rows if r["depth"] == 0),
                   "bytes": sum(r["size"] for r in rows), "empty_files": sum(1 for r in rows if r["size"] == 0),
                   "empty_directories": empty_dirs, "directories_containing_files": len(dirs_with_files)},
        "directories_by_depth": counter(dir_depths),
        "files_by_depth": counter(r["depth"] for r in rows),
        "by_extension": {e: {"files": len(g), "bytes": sum(r["size"] for r in g)}
                         for e, g in sorted(_group(rows, "ext").items(), key=lambda kv: -len(kv[1]))},
        "by_sniffed_format": counter(r["format"] for r in rows),
        "extension_format_mismatches": sum(1 for r in rows if not r["ext_matches_format"]),
        "integrity": counter(r["integrity"] for r in rows),
        "unreadable_files": sum(1 for r in rows if r["format"] == "unreadable"),
        "file_size_bytes": {e: describe(r["size"] for r in g) for e, g in _group(rows, "ext").items()},
        "file_size_histogram_MB": histogram((r["size"] / 2**20 for r in rows), [0.1, 0.5, 1, 5, 10, 25, 50, 100]),
        "largest_files": [{"rank": i + 1, "ext": r["ext"], "MB": round(r["size"] / 2**20, 1), "top_dir": r["top_dir_label"]}
                          for i, r in enumerate(sorted(rows, key=lambda r: -r["size"])[:15])],
        "top_level_directories_pseudonymous": {
            lab: {"files": len(g), "bytes": sum(r["size"] for r in g), "max_depth": max(r["depth"] for r in g),
                  "by_extension": counter(r["ext"] for r in g)}
            for lab, g in sorted(by_top.items())},
        "exact_duplicates": {
            "duplicate_groups": len(dup_groups),
            "files_in_duplicate_groups": sum(len(g) for g in dup_groups.values()),
            "redundant_copies": sum(len(g) - 1 for g in dup_groups.values()),
            "redundant_bytes": sum((len(g) - 1) * g[0]["size"] for g in dup_groups.values()),
            "group_size_distribution": counter(len(g) for g in dup_groups.values()),
            "by_extension_redundant_copies": counter(g[0]["ext"] for g in dup_groups.values() for _ in g[1:]),
            "groups_spanning_multiple_top_dirs": sum(1 for g in dup_groups.values() if len({r["top_dir_label"] for r in g}) > 1),
            "groups_with_differing_file_names": sum(1 for g in dup_groups.values() if len({r["name"].lower() for r in g}) > 1),
            "unique_files_after_dedup": len(by_hash),
            "unique_bytes_after_dedup": sum(g[0]["size"] for g in by_hash.values()),
        },
        "name_signals": {
            "files_with_language_token_in_name": sum(1 for r in rows if r["name_lang_token"]),
            "language_tokens_in_names": counter(r["name_lang_token"] for r in rows if r["name_lang_token"]),
            "language_variant_name_groups(>=2 languages)": len(multi_lang),
            "language_variant_group_language_sets": counter(",".join(sorted(v)) for v in multi_lang.values()),
            "same_name_different_content_groups": len(same_name_diff),
        },
        "mtime_year_utc": counter(r["mtime_utc"][:4] for r in rows),
        "runtime": {"seconds": t.s(), "peak_rss_mb": peak_rss_mb()},
    }
    write_private_json(priv / "pass1_stats_private.json", summary)
    write_public_json(pub, priv, dataset, "pass1_summary.json", summary)
    say(f"pass1 done in {t.s()} s: {len(dup_groups)} duplicate groups, "
        f"{summary['extension_format_mismatches']} ext/format mismatches, "
        f"{sum(1 for r in rows if r['integrity'] != 'ok')} integrity flags")


def _group(rows, key):
    g = defaultdict(list)
    for r in rows:
        g[r[key]].append(r)
    return g


if __name__ == "__main__":
    main()
