"""Tiled VLM transcription of a large ruled table: header rows + 4 data rows per request (geometry from the vector grid).
Compares mark positions per row with pixel-ink detection and numbers with region Tesseract. Aggregates only.
  python -I vlm_tiles.py <review_no> <table_index 1-based> [rows_per_tile]"""
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DS, OUT, render  # noqa: E402
from region import ink, rot_box  # noqa: E402
from vlm import P_TABLE, ask  # noqa: E402

SYM = re.compile(r"●|○|×|✓|✔|•|\[mark\]|^[xX]$")


def main():
    import pdfplumber
    from PIL import Image
    no, ti = int(sys.argv[1]), int(sys.argv[2])
    per = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    B = json.load(open(OUT / "bench_outputs.json", encoding="utf-8"))
    R = json.load(open(OUT / "region_outputs.json", encoding="utf-8"))
    r = next(v for v in R.values() if v["review_no"] == no)
    t = B["sample"][no - 1]
    path, page = DS / t["file_path"], t["page"]
    dpi = 300
    sc = dpi / 72
    img, _ = render(path, page, dpi=dpi, gray=False)
    with pdfplumber.open(str(path)) as pdf:
        tabs = [tb for tb in pdf.pages[page - 1].find_tables() if len(tb.cells) >= 4]
    tabs = [tb for tb in tabs if len(tb.cells) >= 60 or sum(1 for rr in tb.extract() for v in rr if v and str(v).strip()) >= 0.2 * len(tb.cells)]
    tb, info = tabs[ti - 1], r["tables"][ti - 1]
    a = info["rotation"]
    x0, y0 = tb.bbox[0] * sc, tb.bbox[1] * sc
    crop = img.crop(tuple(int(v * sc) for v in tb.bbox))
    rc = crop.rotate(a, expand=True)
    raw = [((c[0] * sc) - x0, (c[1] * sc) - y0, (c[2] * sc) - x0, (c[3] * sc) - y0) for c in tb.cells]
    cells = [rot_box(b, crop.width, crop.height, a) for b in raw]
    mark = [ink(crop, b) > 0.04 for b in raw]
    # row bands (rotated coordinates) and the column order within each band
    order = sorted(range(len(cells)), key=lambda i: (cells[i][1], cells[i][0]))
    tol = max(4, statistics.median(c[3] - c[1] for c in cells) * 0.4)
    bands, cur, top = [], [], None
    for i in order:
        if top is None or abs(cells[i][1] - top) <= tol:
            cur.append(i)
            top = cells[i][1] if top is None else top
        else:
            bands.append(cur)
            cur, top = [i], cells[i][1]
    bands.append(cur)
    for b in bands:
        b.sort(key=lambda i: cells[i][0])
    width = max(len(b) for b in bands)
    head = [k for k, b in enumerate(bands) if len(b) < width][:3] or [0]   # leading bands with merged headers
    head = list(range(0, max(head) + 1)) if head[0] == 0 else [0]
    body = [k for k in range(len(bands)) if k not in head]
    band_box = lambda k: (0, int(min(cells[i][1] for i in bands[k])), rc.width, int(max(cells[i][3] for i in bands[k])))
    hdr_img = [rc.crop(band_box(k)) for k in head]
    stats = {"bands": len(bands), "header_bands": len(head), "width_cols": width, "tiles": 0, "rows_compared": 0,
             "ink_marks": 0, "vlm_marks": 0, "mark_pos_agree": 0, "mark_pos_union": 0, "rows_col_mismatch": 0,
             "seconds": 0, "finish_length": 0}
    out_md = []
    for s in range(0, len(body), per):
        ks = body[s:s + per]
        parts = hdr_img + [rc.crop(band_box(k)) for k in ks]
        canvas = Image.new("RGB", (rc.width, sum(p.height for p in parts)), "white")
        y = 0
        for p in parts:
            canvas.paste(p, (0, y))
            y += p.height
        txt, sec, usage, fin = ask(canvas, P_TABLE + f" The first {len(head)} row(s) are the column headers; then {len(ks)} data rows follow.",
                                   max_side=2400, max_tokens=2048)
        stats["tiles"] += 1
        stats["seconds"] += sec
        stats["finish_length"] += fin == "length"
        out_md.append(txt)
        rows = [l for l in txt.split("\n") if l.strip().startswith("|") and not re.fullmatch(r"[\s|:\-]+", l)]
        data_rows = rows[-len(ks):] if len(rows) >= len(ks) else rows
        for k, row in zip(ks, data_rows):
            vals = [c.strip() for c in row.strip().strip("|").split("|")]
            ink_pos = {j for j, i in enumerate(bands[k]) if mark[i]}
            stats["rows_compared"] += 1
            if len(vals) != len(bands[k]):
                stats["rows_col_mismatch"] += 1
            vlm_pos = {j for j, v in enumerate(vals) if SYM.search(v)}
            stats["ink_marks"] += len(ink_pos)
            stats["vlm_marks"] += len(vlm_pos)
            stats["mark_pos_agree"] += len(ink_pos & vlm_pos)
            stats["mark_pos_union"] += len(ink_pos | vlm_pos)
    S = json.load(open(OUT / "vlm_outputs.json", encoding="utf-8"))
    S[f"tiles:{t['key']}:t{ti}"] = {"review_no": no, "table": ti, "text": "\n\n".join(out_md), "stats": stats,
                                    "provenance": "generated", "verification_status": "unverified",
                                    "source": {"file_path": t["file_path"], "page": page}}
    json.dump(S, open(OUT / "vlm_outputs.json", "w", encoding="utf-8"), ensure_ascii=False)
    stats["mark_jaccard"] = round(stats["mark_pos_agree"] / stats["mark_pos_union"], 3) if stats["mark_pos_union"] else None
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
