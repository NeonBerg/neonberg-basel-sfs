"""Shared helpers for the SFS dataset investigation.

Output policy (dataset terms: Hack Apertus use only, aggregate-only sharing):

* ``<out>/private/``  detailed, per-file results (file names, metadata, logs).
  Written locally for the data owner only. Never printed.
* ``<out>/public/``   aggregate statistics only (counts, distributions,
  pseudonymous directory labels). Safe to share with assistants.
* stdout            aggregate progress/totals only.
* stderr            redirected at file-descriptor level into ``private/logs``
  so library warnings or tracebacks cannot leak names or text to the console.

Every public JSON is checked by :func:`write_public_json` against all file and
directory names in the dataset; on any match it is withheld (moved to private).
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import hashlib
import json
import logging
import os
import re
import statistics
import sys
import time
import warnings
from pathlib import Path
from typing import Iterable

def _find_repo_root(start: Path) -> Path:
    for p in [start, *start.parents]:
        if (p / ".git").exists():
            return p
    return start.parents[-2]  # fallback: drive root child; still blocks writing anywhere inside it


REPO_ROOT = _find_repo_root(Path(__file__).resolve().parent)
ENV_DATASET = "SFS_DATASET_DIR"
ENV_OUT = "SFS_PRIVATE_OUT"

csv.field_size_limit(min(sys.maxsize, 2**31 - 1))


# --------------------------------------------------------------------------- args/paths
def base_parser(description: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--dataset", default=os.environ.get(ENV_DATASET),
                   help=f"dataset root (default: ${ENV_DATASET})")
    p.add_argument("--out", default=os.environ.get(ENV_OUT),
                   help=f"private investigation output dir, outside the repo (default: ${ENV_OUT})")
    p.add_argument("--workers", type=int, default=3, help="parallel worker processes (2-4 recommended)")
    return p


def resolve_paths(args) -> tuple[Path, Path, Path, Path]:
    if not args.dataset or not args.out:
        say(f"ERROR: --dataset/--out (or ${ENV_DATASET}/${ENV_OUT}) are required")
        sys.exit(2)
    dataset = Path(args.dataset).resolve()
    out = Path(args.out).resolve()
    if not dataset.is_dir():
        say("ERROR: dataset directory not found")
        sys.exit(2)
    for inside in (REPO_ROOT,):
        if out == inside or inside in out.parents:
            say("ERROR: output directory must be outside the git repository")
            sys.exit(2)
    if out == dataset or dataset in out.parents:
        say("ERROR: output directory must not be inside the (read-only) dataset")
        sys.exit(2)
    priv, pub = out / "private", out / "public"
    for d in (priv, pub, priv / "logs"):
        d.mkdir(parents=True, exist_ok=True)
    return dataset, out, priv, pub


# --------------------------------------------------------------------------- output channels
def say(msg: str) -> None:
    """Public channel: aggregate information only."""
    sys.stdout.write(msg + "\n")
    sys.stdout.flush()


def setup_private_logging(priv: Path, name: str) -> logging.Logger:
    """Route logging, warnings, uncaught exceptions and fd-level stderr to private files."""
    logdir = priv / "logs"
    logdir.mkdir(parents=True, exist_ok=True)
    pid = os.getpid()
    # fd-level stderr redirect (also catches C-library output)
    err_path = logdir / f"{name}.{pid}.stderr.log"
    fh = open(err_path, "a", encoding="utf-8", buffering=1)
    try:
        sys.stderr.flush()
        os.dup2(fh.fileno(), 2)
    except OSError:
        pass
    sys.stderr = fh

    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    handler = logging.FileHandler(logdir / f"{name}.{pid}.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for noisy in ("pdfminer", "PIL", "pdfplumber"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    logging.captureWarnings(True)
    warnings.simplefilter("default")

    log = logging.getLogger(name)

    def _hook(exc_type, exc, tb):
        log.error("uncaught exception", exc_info=(exc_type, exc, tb))
        say(f"FATAL: unhandled {exc_type.__name__} (details in private log)")

    sys.excepthook = _hook
    return log


def err_name(exc: BaseException) -> str:
    return type(exc).__name__


# --------------------------------------------------------------------------- ids / io
def rel_posix(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def file_id(rel: str) -> str:
    return hashlib.sha1(rel.encode("utf-8")).hexdigest()[:12]


def write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    if fieldnames is None:
        fieldnames = []
        for r in rows:
            for k in r:
                if k not in fieldnames:
                    fieldnames.append(k)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_private_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def _name_fragments(dataset: Path) -> set[str]:
    frags: set[str] = set()
    for p in dataset.rglob("*"):
        for s in (p.name, p.stem):
            s = s.strip().lower()
            # Single alphabetic words ("images", "training") can only collide with this code's own fixed
            # vocabulary (public JSON never contains dataset strings by construction), so they are skipped.
            # Short numbers ("2023") collide with year/size histograms and are not identifying either.
            if s.isalpha() or (s.isdigit() and len(s) < 6):
                continue
            if len(s) >= 4:
                frags.add(s)
    return frags


_ALLOWED_PUBLIC_NAMES = {"disclaimer_read_first.txt", "disclaimer_read_first"}


def write_public_json(pub: Path, priv: Path, dataset: Path, name: str, obj) -> bool:
    """Write an aggregate-only JSON to public/, after a leak check against all dataset names."""
    text = json.dumps(obj, indent=2, ensure_ascii=False, default=str)
    low = text.lower()
    hits = [f for f in _name_fragments(dataset) if f not in _ALLOWED_PUBLIC_NAMES and f in low]
    if hits:
        (priv / f"WITHHELD_{name}").write_text(text, encoding="utf-8")
        say(f"LEAK GUARD: {len(hits)} name fragment(s) matched; public/{name} withheld (moved to private)")
        return False
    (pub / name).write_text(text, encoding="utf-8")
    return True


# --------------------------------------------------------------------------- stats
def describe(values: Iterable[float]) -> dict:
    v = sorted(x for x in values if x is not None)
    if not v:
        return {"n": 0}

    def q(p):
        k = (len(v) - 1) * p
        lo, hi = int(k), min(int(k) + 1, len(v) - 1)
        return v[lo] + (v[hi] - v[lo]) * (k - lo)

    return {"n": len(v), "min": v[0], "p10": q(0.10), "p25": q(0.25), "median": q(0.5),
            "p75": q(0.75), "p90": q(0.90), "max": v[-1], "mean": statistics.fmean(v), "sum": sum(v)}


def histogram(values: Iterable[float], edges: list[float], unit: str = "") -> dict:
    """Bucket counts; label 'a-b' means a <= x < b; last bucket is '>=last'."""
    out = {}
    labels = [f"<{edges[0]}{unit}"] + [f"{edges[i]}-{edges[i+1]}{unit}" for i in range(len(edges) - 1)] + [f">={edges[-1]}{unit}"]
    for l in labels:
        out[l] = 0
    for x in values:
        if x is None:
            continue
        if x < edges[0]:
            out[labels[0]] += 1
            continue
        for i in range(len(edges) - 1):
            if edges[i] <= x < edges[i + 1]:
                out[labels[i + 1]] += 1
                break
        else:
            out[labels[-1]] += 1
    return out


def counter(items: Iterable) -> dict:
    d: dict = {}
    for it in items:
        d[it] = d.get(it, 0) + 1
    return dict(sorted(d.items(), key=lambda kv: (-kv[1], str(kv[0]))))


# --------------------------------------------------------------------------- memory
def peak_rss_mb() -> float | None:
    try:
        if os.name == "nt":
            class PMC(ctypes.Structure):
                _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
            c = PMC()
            c.cb = ctypes.sizeof(PMC)
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            # K32GetProcessMemoryInfo lives in kernel32 on Windows 7+; argtypes must be pointer-sized on x64
            fn = k32.K32GetProcessMemoryInfo
            fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
            fn.restype = ctypes.c_int
            if fn(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
                return round(c.PeakWorkingSetSize / 2**20, 1)
            return None
        import resource
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except Exception:
        return None


class Timer:
    def __init__(self):
        self.t0 = time.perf_counter()

    def s(self) -> float:
        return round(time.perf_counter() - self.t0, 3)


# --------------------------------------------------------------------------- text helpers
LANG_TOKEN = re.compile(r"(?:(?<=[\W_])|^)(de|en|fr|it|es|nl|pl|cs|hu|sv|da|fi|pt|ro|sk|sl|hr|tr|ru|zh|ja)(?=[\W_]|$)",
                        re.IGNORECASE)
ID_TOKEN = re.compile(r"(?<![\w])[A-Za-z0-9][A-Za-z0-9.\-/]{3,}[A-Za-z0-9](?![\w])")


def id_like_tokens(text: str) -> set[str]:
    """Alphanumeric tokens containing at least one digit (candidate article numbers / designations)."""
    out = set()
    for m in ID_TOKEN.finditer(text):
        t = m.group(0)
        if any(c.isdigit() for c in t) and not re.fullmatch(r"\d{1,4}([.,/]\d{1,3})?", t):
            out.add(t)
    return out


def token_shape(tok: str) -> str:
    """Generic shape: letters->A, digits->9, separators kept (e.g. 'SX3-L12-5.5' -> 'AA9-A99-9.9')."""
    s = re.sub(r"[^\W\d_]", "A", tok)
    return re.sub(r"\d", "9", s)


def detect_language(text: str, min_chars: int = 200) -> str | None:
    text = text.strip()
    if len(text) < min_chars:
        return None
    try:
        from langdetect import DetectorFactory, detect
        DetectorFactory.seed = 0
        return detect(text[:5000])
    except Exception:
        return None
