"""Region-based OCR prototype for the priority review pages (private).

Vector pages: pdfplumber finds the ruled cell grid even when the text layer is garbled; each table is rotated to its
reading orientation (chosen by OCR quality over 0/90/180/270), OCR'd once (best models, 4 languages, 400 dpi, psm 6),
and every word is assigned to its cell -> Markdown rows keep row/column relationships. Text outside tables: page OCR
with the table areas blanked. Scans / image pages: OSD rotation + psm 6 (row-preserving) with column gaps marked ' | '.
Console: aggregates only."""
import json
import statistics
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BEST, DS, OUT, osd, render, tesseract  # noqa: E402

DPI = 400
LANG = "deu+eng+fra+ita"
PRIORITY = [1, 2, 3, 4, 5, 6, 18, 19, 20, 21, 22, 23, 29, 30]


def rot_point(x, y, w, h, a):
    return {0: (x, y), 90: (y, w - x), 180: (w - x, h - y), 270: (h - y, x)}[a]


def rot_box(b, w, h, a):
    (x0, y0), (x1, y1) = rot_point(b[0], b[1], w, h, a), rot_point(b[2], b[3], w, h, a)
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def quality(words):
    return sum(len(t) for *_, c, t in words if c >= 60)


def best_rotation(img):
    scores = {}
    for a in (0, 90, 270, 180):
        w = tesseract(img.rotate(a, expand=True), LANG, psm=6, tessdata=BEST, dpi=DPI)
        scores[a] = (quality(w), w)
    a = max(scores, key=lambda k: scores[k][0])
    return a, scores


def tsv_words(img):
    """Word boxes from tesseract TSV (psm 6) - re-run here to keep coordinates."""
    import csv, io, os, subprocess, tempfile
    from common import EXE
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "p.png"
        img.save(f)
        r = subprocess.run([EXE, str(f), "stdout", "-l", LANG, "--psm", "6", "--dpi", str(DPI), "tsv"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", env={**os.environ, "TESSDATA_PREFIX": BEST, "OMP_THREAD_LIMIT": "1"})
    out = []
    for w in csv.DictReader(io.StringIO(r.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        if w.get("level") == "5" and (w.get("text") or "").strip():
            x, y, ww, hh = (int(w[k]) for k in ("left", "top", "width", "height"))
            out.append({"x0": x, "y0": y, "x1": x + ww, "y1": y + hh, "conf": float(w["conf"]), "text": w["text"].strip(),
                        "line": (int(w["block_num"]), int(w["par_num"]), int(w["line_num"]))})
    return out


def rows_with_gaps(words):
    """Group words into lines (tesseract line ids) and mark large horizontal gaps as column breaks."""
    lines = {}
    for w in words:
        lines.setdefault(w["line"], []).append(w)
    out = []
    for _, ws in sorted(lines.items(), key=lambda kv: (statistics.median(w["y0"] for w in kv[1]), kv[0])):
        ws.sort(key=lambda w: w["x0"])
        ch = statistics.median((w["x1"] - w["x0"]) / max(len(w["text"]), 1) for w in ws)
        parts, cur = [], [ws[0]["text"]]
        for a, b in zip(ws, ws[1:]):
            if b["x0"] - a["x1"] > 2.5 * ch:
                parts.append(" ".join(cur))
                cur = []
            cur.append(b["text"])
        parts.append(" ".join(cur))
        out.append(" | ".join(parts))
    return "\n".join(out)


def ink(img, box):
    """Share of dark pixels inside a cell (borders excluded)."""
    x0, y0, x1, y1 = box
    dx, dy = (x1 - x0) * 0.18, (y1 - y0) * 0.18
    c = img.crop((int(x0 + dx), int(y0 + dy), int(x1 - dx), int(y1 - dy)))
    if c.width < 3 or c.height < 3:
        return 0.0
    h = c.convert("L").histogram()
    return sum(h[:128]) / max(1, sum(h))


def table_markdown(cells_rot, words, marks=None):
    """cells_rot: list of rotated cell boxes; words: tesseract words in the same rotated crop coordinates."""
    filled = {}
    for w in words:
        cx, cy = (w["x0"] + w["x1"]) / 2, (w["y0"] + w["y1"]) / 2
        for i, (x0, y0, x1, y1) in enumerate(cells_rot):
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                filled.setdefault(i, []).append(w)
                break
    # rows: cluster cells by top edge
    order = sorted(range(len(cells_rot)), key=lambda i: (cells_rot[i][1], cells_rot[i][0]))
    rows, cur, top = [], [], None
    tol = max(4, statistics.median(c[3] - c[1] for c in cells_rot) * 0.4)
    for i in order:
        if top is None or abs(cells_rot[i][1] - top) <= tol:
            cur.append(i)
            top = cells_rot[i][1] if top is None else top
        else:
            rows.append(cur)
            cur, top = [i], cells_rot[i][1]
    if cur:
        rows.append(cur)
    md = []
    for r in rows:
        r.sort(key=lambda i: cells_rot[i][0])
        vals = []
        for i in r:
            ws = sorted(filled.get(i, []), key=lambda w: (w["line"], w["x0"]))
            txt = " ".join(w["text"] for w in ws).replace("|", "\\|")
            if not txt and marks and marks.get(i):
                txt = "[mark]"                       # symbol (dot/cross/check) drawn in the cell, not text
            vals.append(txt)
        md.append("| " + " | ".join(vals) + " |")
    n_filled = sum(1 for i in range(len(cells_rot)) if filled.get(i) or (marks and marks.get(i)))
    return "\n".join(md), len(rows), n_filled


def process(t):
    import pdfplumber
    path, page = DS / t["file_path"], t["page"]
    img, pdf_rot = render(path, page, dpi=DPI)
    scale = DPI / 72
    info = {"key": t["key"], "review_no": t["review_no"], "tables": [], "method": None}
    parts = []
    with pdfplumber.open(str(path)) as pdf:
        pp = pdf.pages[page - 1]
        tabs = [tb for tb in pp.find_tables() if len(tb.cells) >= 4] if pdf_rot == 0 else []
        # a ruled frame around a drawing is not a data table: needs some text-layer content or a real grid size
        tabs = [tb for tb in tabs if len(tb.cells) >= 60
                or sum(1 for r in tb.extract() for v in r if v and str(v).strip()) >= 0.2 * len(tb.cells)]
    if tabs:
        info["method"] = "vector_table_cells"
        masked = img.copy()
        from PIL import ImageDraw
        dr = ImageDraw.Draw(masked)
        for k, tb in enumerate(tabs, 1):
            x0, y0, x1, y1 = (v * scale for v in tb.bbox)
            crop = img.crop((int(x0), int(y0), int(x1), int(y1)))
            dr.rectangle([x0, y0, x1, y1], fill=255)
            a, scores = best_rotation(crop)
            rc = crop.rotate(a, expand=True)
            words = tsv_words(rc)
            cells = [rot_box(((c[0] * scale) - x0, (c[1] * scale) - y0, (c[2] * scale) - x0, (c[3] * scale) - y0),
                             crop.width, crop.height, a) for c in tb.cells]
            raw_cells = [((c[0] * scale) - x0, (c[1] * scale) - y0, (c[2] * scale) - x0, (c[3] * scale) - y0) for c in tb.cells]
            marks = {i: ink(crop, b) > 0.04 for i, b in enumerate(raw_cells)}
            md, nrows, nfilled = table_markdown(cells, words, marks)
            info["marks"] = info.get("marks", 0) + md.count("[mark]")
            parts.append(f"<!-- table {k} | rotation {a} | cells {len(cells)} | filled {nfilled} -->\n{md}")
            info["tables"].append({"rotation": a, "cells": len(cells), "filled": nfilled, "rows": nrows,
                                   "words": len(words), "rot_scores": {str(k2): v[0] for k2, v in scores.items()}})
        o = osd(masked.resize((masked.width * 3 // 4, masked.height * 3 // 4)))
        a = o["osd_rotate"] if (o["osd_conf"] or 0) >= 2 and o["osd_rotate"] else 0
        rest = rows_with_gaps(tsv_words(masked.rotate(-a, expand=True)))
        if rest.strip():
            parts.append(f"<!-- text outside tables | rotation {a} -->\n{rest}")
    else:
        info["method"] = "layout_rows"
        a2, sc = best_rotation(img.resize((img.width // 2, img.height // 2)))   # measured OCR quality, not OSD
        a = (360 - a2) % 360 if a2 else 0
        info["rot_scores"] = {str(k): v[0] for k, v in sc.items()}
        words = tsv_words(img.rotate(-a, expand=True))
        info["page_rotation"] = a
        info["words"] = len(words)
        info["mean_conf"] = round(sum(w["conf"] for w in words) / len(words), 1) if words else None
        parts.append(f"<!-- layout rows | rotation {a} -->\n{rows_with_gaps(words)}")
    info["text"] = "\n\n".join(parts)
    return info


def main():
    B = json.load(open(OUT / "bench_outputs.json", encoding="utf-8"))
    tasks = [{**B["sample"][i - 1], "review_no": i} for i in PRIORITY]
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(process, tasks))
    json.dump({r["key"]: r for r in res}, open(OUT / "region_outputs.json", "w", encoding="utf-8"), ensure_ascii=False)
    for r in res:
        tb = r["tables"]
        print(r["review_no"], r["method"], "tables", len(tb), "rot", [x["rotation"] for x in tb] or r.get("page_rotation"),
              "cells", sum(x["cells"] for x in tb), "filled", sum(x["filled"] for x in tb), "rows", sum(x["rows"] for x in tb),
              "words", sum(x["words"] for x in tb) or r.get("words"), "conf", r.get("mean_conf"), "marks", r.get("marks"),
              "rot_scores", r.get("rot_scores") or [x["rot_scores"] for x in tb])


if __name__ == "__main__":
    main()
