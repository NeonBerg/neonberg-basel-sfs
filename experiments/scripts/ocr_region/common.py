"""Shared helpers for the OCR accuracy study (private, local only)."""
import csv
import io
import json
import os
import re
import subprocess
import tempfile
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

DS = Path(os.environ["SFS_DATASET_DIR"])                       # raw dataset (read-only, outside the repo)
KB = Path(os.environ.get("SFS_KB_SHARD", "."))                 # private extraction shard
SID = Path(os.environ.get("SFS_SID_CORPUS", "."))              # optional comparison corpus
OUT = Path(os.environ.get("SFS_OCR_EVAL_OUT", Path(__file__).resolve().parent))   # private outputs
EXE = os.environ.get("TESSERACT_EXE", "tesseract")
FAST = os.environ.get("TESSDATA_FAST", "")                    # tessdata (fast models)
BEST = os.environ.get("TESSDATA_BEST", "")                    # tessdata_best
NUMRE = re.compile(r"[-−+±]?\d+(?:[.,']\d+)*")


def render(path, page, dpi=300, extra_rotation=0, gray=True):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(path))
    pg = pdf[page - 1]
    img = pg.render(scale=dpi / 72, rotation=extra_rotation, grayscale=gray).to_pil()
    return img, pg.get_rotation()


def tesseract(img, lang, psm=3, tessdata=FAST, dpi=300, extra=()):
    os.environ["OMP_THREAD_LIMIT"] = "1"
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "p.png"
        img.save(f)
        r = subprocess.run([EXE, str(f), "stdout", "-l", lang, "--psm", str(psm), "--dpi", str(dpi), *extra, "tsv"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={**os.environ, "TESSDATA_PREFIX": tessdata}, timeout=600)
    rows = list(csv.DictReader(io.StringIO(r.stdout), delimiter="\t", quoting=csv.QUOTE_NONE))
    words = []
    for w in rows:
        if w.get("level") == "5" and (w.get("text") or "").strip():
            words.append((int(w["block_num"]), int(w["par_num"]), int(w["line_num"]), float(w["conf"]), w["text"].strip()))
    return words


def words_to_text(words, min_conf=None):
    lines = defaultdict(list)
    for b, p, l, c, t in words:
        if min_conf is None or c >= min_conf:
            lines[(b, p, l)].append(t)
    return "\n".join(" ".join(v) for _, v in sorted(lines.items()))


def osd(img):
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "p.png"
        img.save(f)
        r = subprocess.run([EXE, str(f), "stdout", "--psm", "0"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env={**os.environ, "TESSDATA_PREFIX": FAST}, timeout=300)
    o = dict(re.findall(r"^([A-Za-z ]+):\s*(\S+)", r.stdout, flags=re.M))
    try:
        return {"osd_rotate": int(o["Rotate"]), "osd_conf": float(o["Orientation confidence"]), "osd_script": o.get("Script")}
    except (KeyError, ValueError):
        return {"osd_rotate": None, "osd_conf": None, "osd_script": None}


# ----------------------------------------------------------------------------- metrics (exact, bit-parallel)
def levenshtein(a, b):
    """Exact edit distance (Myers/Hyyrö bit-vector); a, b: str or list of hashables."""
    if len(a) < len(b):
        a, b = b, a
    m = len(b)
    if m == 0:
        return len(a)
    peq = defaultdict(int)
    for i, c in enumerate(b):
        peq[c] |= 1 << i
    mask, last = (1 << m) - 1, 1 << (m - 1)
    pv, mv, score = mask, 0, m
    for c in a:
        eq = peq.get(c, 0)
        xv = eq | mv
        xh = (((eq & pv) + pv) ^ pv) | eq
        ph = (mv | ~(xh | pv)) & mask
        mh = pv & xh
        if ph & last:
            score += 1
        elif mh & last:
            score -= 1
        ph = ((ph << 1) | 1) & mask
        mh = (mh << 1) & mask
        pv = (mh | ~(xv | ph)) & mask
        mv = ph & xv
    return score


def lcs(a, b):
    """Length of the longest common subsequence (bit-parallel)."""
    if not a or not b:
        return 0
    peq = defaultdict(int)
    for i, c in enumerate(b):
        peq[c] |= 1 << i
    mask = (1 << len(b)) - 1
    v = mask
    for c in a:
        u = v & peq.get(c, 0)
        v = ((v + u) | (v - u)) & mask
    return len(b) - bin(v).count("1")


def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", (s or "").replace("\x02", "-"))).strip()


def words(s):
    return norm(s).split()


def metrics(ref, hyp):
    r, h = norm(ref), norm(hyp)
    rw, hw = r.split(), h.split()
    vocab = {}
    ri = [vocab.setdefault(w, len(vocab)) for w in rw]
    hi = [vocab.setdefault(w, len(vocab)) for w in hw]
    cer = levenshtein(r, h) / max(len(r), 1)
    wer = levenshtein(ri, hi) / max(len(ri), 1)
    rc, hc = Counter(rw), Counter(hw)
    common = sum((rc & hc).values())
    bow_p, bow_r = common / max(len(hw), 1), common / max(len(rw), 1)
    order = lcs(ri, hi) / common if common else None          # 1.0 = shared words in the same order
    rn, hn = Counter(NUMRE.findall(r)), Counter(NUMRE.findall(h))
    nc = sum((rn & hn).values())
    return {"cer": round(cer, 4), "wer": round(wer, 4), "word_recall": round(bow_r, 4), "word_precision": round(bow_p, 4),
            "order": None if order is None else round(order, 4), "num_ref": sum(rn.values()), "num_hyp": sum(hn.values()),
            "num_exact_recall": round(nc / sum(rn.values()), 4) if rn else None,
            "num_exact_precision": round(nc / sum(hn.values()), 4) if hn else None}


def jl(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]
