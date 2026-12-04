"""Shard I/O: per-document cache (checkpoint + idempotent re-runs), shard assembly, private logging.

Console output must stay aggregate-only (no file names, text or identifiers). Details go to <shard>/logs/.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from pathlib import Path

RECORD_FILES = ["manifest", "pages", "chunks", "tables", "images", "issues"]


def say(msg: str) -> None:
    sys.stdout.write(msg + "\n")
    sys.stdout.flush()


def setup_private_logging(logdir: Path, name: str) -> logging.Logger:
    logdir.mkdir(parents=True, exist_ok=True)
    fh = open(logdir / f"{name}.{os.getpid()}.stderr.log", "a", encoding="utf-8", buffering=1)
    try:
        sys.stderr.flush()
        os.dup2(fh.fileno(), 2)
    except OSError:
        pass
    sys.stderr = fh
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    h = logging.FileHandler(logdir / f"{name}.{os.getpid()}.log", encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(h)
    root.setLevel(logging.INFO)
    for noisy in ("pdfminer", "PIL", "pdfplumber"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    logging.captureWarnings(True)
    return logging.getLogger(name)


def write_jsonl(path: Path, records: list[dict]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


_SURR = re.compile("[\ud800-\udfff]")


def fix_surrogates(obj):
    """Join UTF-16 surrogate pairs emitted per code unit by PDF text layers; replace lone ones with U+FFFD.
    pdfium's line-break hyphen marker (U+0002 / U+FFFE) becomes the printed hyphen."""
    if isinstance(obj, str):
        if "\x02" in obj or "\ufffe" in obj:
            obj = obj.replace("\x02", "-").replace("\ufffe", "-")
        if not _SURR.search(obj):
            return obj
        s = obj.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
        return _SURR.sub("\ufffd", s)
    if isinstance(obj, list):
        return [fix_surrogates(v) for v in obj]
    if isinstance(obj, dict):
        return {k: fix_surrogates(v) for k, v in obj.items()}
    return obj


def write_doc_cache(shard: Path, did: str, result: dict) -> None:
    """One JSON file per document = checkpoint; a re-run of that document replaces it."""
    result = fix_surrogates(result)
    d = shard / "_cache"
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f"{did}.json.tmp"
    tmp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, d / f"{did}.json")


def cached_doc_ids(shard: Path) -> set[str]:
    d = shard / "_cache"
    return {p.stem for p in d.glob("*.json")} if d.exists() else set()


def assemble_shard(shard: Path) -> dict:
    """Concatenate all cached documents into the shard JSONL files + markdown/. Returns record counts."""
    recs = {k: [] for k in RECORD_FILES}
    md_dir = shard / "markdown"
    md_dir.mkdir(parents=True, exist_ok=True)
    for p in sorted((shard / "_cache").glob("*.json")):
        res = json.loads(p.read_text(encoding="utf-8"))
        for k in RECORD_FILES:
            recs[k].extend(res.get(k, []))
        (md_dir / f"{res['manifest'][0]['doc_id']}.md").write_text(res["markdown"], encoding="utf-8", newline="\n")
    for k, v in recs.items():
        write_jsonl(shard / f"{k}.jsonl", v)
    return {k: len(v) for k, v in recs.items()}
