"""Pass 4 — stratified extraction benchmark (sample-based).

Strata (from pass 2 page records): ruled-table pages, multi-column pages, plain text pages,
full-page-image-with-text-layer pages, scanned pages, graphics/low-text pages, garbled pages.
Up to --per-stratum pages each, from distinct documents where possible (seeded random).

Per sampled page:
  pypdfium2 text, pdfplumber text, pdfplumber tables  -> seconds, chars, tables/cells
  agreement pypdfium2 vs pdfplumber                  -> token-sequence similarity,
                                                        numeric-token Jaccard, id-like-token Jaccard
  pypdfium2 render at --dpi                          -> seconds, PNG bytes (page-image storage estimate)
  embedded image decode (pypdfium2 get_bitmap)       -> seconds, count
Office files (all docx/pptx/xlsx): time a simple full conversion to Markdown.

Private: private/bench_pages.csv, private/bench_office.csv,
         private/bench_samples/*.md (+ .png with --save-renders) for manual quality review
Public:  public/pass4_summary.json (per-stratum aggregates + corpus-wide time/storage estimates)

Usage:
  python -I src/data_processing/investigation/pass4_benchmark.py --dataset <root> --out <private_out> [--per-stratum 12] [--dpi 150]
"""
from __future__ import annotations

import difflib
import io
import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (Timer, base_parser, counter, describe, err_name, id_like_tokens, peak_rss_mb,  # noqa: E402
                    read_csv, resolve_paths, say, setup_private_logging, write_csv, write_private_json,
                    write_public_json)

NUM = re.compile(r"(?<![\w.])[-+]?\d+(?:[.,]\d+)?(?![\w])")


def stratum(p: dict) -> str | None:
    c = p.get("page_class")
    if c == "text":
        if p.get("ruled_tables") not in (None, "", "0"):
            return "text_with_ruled_tables"
        if p.get("multicolumn_signal") == "True":
            return "text_multicolumn"
        if p.get("ruled_tables") == "0":
            return "text_plain"
        return None  # text page not in pdfplumber sample
    return {"fullpage_image_with_text_layer": "fullpage_image_with_text_layer", "scanned_image_no_text": "scanned",
            "graphics_low_text": "graphics_low_text", "text_garbled": "text_garbled"}.get(c)


def md_table(rows) -> str:
    rows = [[("" if c is None else str(c)).replace("|", "\\|").replace("\n", " ") for c in r] for r in rows if r]
    if not rows:
        return ""
    w = max(len(r) for r in rows)
    rows = [r + [""] * (w - len(r)) for r in rows]
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * w]
    out += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(out)


def jacc(a: set, b: set):
    if not a and not b:
        return None
    return len(a & b) / len(a | b)


def bench_page(path: str, idx: int, dpi: int, sample_dir: Path | None, tag: str, save_render: bool) -> dict:
    import pdfplumber
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    r = {}
    pdf = pdfium.PdfDocument(path)
    try:
        page = pdf[idx]
        t = Timer()
        tp = page.get_textpage()
        t_pdfium = tp.get_text_range() or ""
        tp.close()
        r["pdfium_text_s"] = t.s()
        t = Timer()
        bmp = page.render(scale=dpi / 72)
        pil = bmp.to_pil()
        r["render_s"] = t.s()
        buf = io.BytesIO()
        pil.save(buf, "PNG", optimize=False)
        r["render_png_kb"] = round(len(buf.getvalue()) / 1024, 1)
        r["render_px"] = f"{pil.width}x{pil.height}"
        if save_render and sample_dir:
            (sample_dir / f"{tag}.png").write_bytes(buf.getvalue())
        t = Timer()
        n_img = 0
        img_kb = 0.0
        for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=4):
            try:
                b = obj.get_bitmap(render=False)
                n_img += 1
                img_kb += b.width * b.height * b.n_channels / 1024
            except Exception:
                pass
        r["embedded_img_decode_s"] = t.s()
        r["embedded_imgs_decoded"] = n_img
        r["embedded_img_raw_kb"] = round(img_kb, 1)
        page.close()
    finally:
        pdf.close()

    with pdfplumber.open(path) as pl:
        pg = pl.pages[idx]
        t = Timer()
        t_plumb = pg.extract_text() or ""
        r["plumber_text_s"] = t.s()
        t = Timer()
        tables = pg.extract_tables()
        r["plumber_tables_s"] = t.s()
        pg.close()
    r["tables"] = len(tables)
    r["table_cells"] = sum(len(row) for tb in tables for row in tb)
    r["table_empty_cell_ratio"] = (round(sum(1 for tb in tables for row in tb for c in row if not (c or "").strip())
                                         / max(1, r["table_cells"]), 3) if tables else "")
    r["chars_pdfium"] = sum(1 for c in t_pdfium if not c.isspace())
    r["chars_plumber"] = sum(1 for c in t_plumb if not c.isspace())
    a, b = t_pdfium.split(), t_plumb.split()
    r["token_seq_similarity"] = round(difflib.SequenceMatcher(None, a[:4000], b[:4000], autojunk=False).ratio(), 3) if (a or b) else ""
    nj = jacc(set(NUM.findall(t_pdfium)), set(NUM.findall(t_plumb)))
    ij = jacc(id_like_tokens(t_pdfium), id_like_tokens(t_plumb))
    r["numeric_token_jaccard"] = "" if nj is None else round(nj, 3)
    r["idlike_token_jaccard"] = "" if ij is None else round(ij, 3)
    r["hyphen_linebreaks_pdfium"] = len(re.findall(r"\w-\r?\n\w", t_pdfium))
    if sample_dir:
        md = [f"# sample {tag}", "", "## pypdfium2 text", "", "```", t_pdfium, "```", "",
              "## pdfplumber text", "", "```", t_plumb, "```", ""]
        for k, tb in enumerate(tables, 1):
            md += [f"## pdfplumber table {k}", "", md_table(tb), ""]
        (sample_dir / f"{tag}.md").write_text("\n".join(md), encoding="utf-8")
    return r


def office_to_md(kind: str, path: str) -> tuple[str, int]:
    if kind == "docx":
        import docx
        d = docx.Document(path)
        parts = []
        body = d.element.body
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        for el in body.iterchildren():
            tag = el.tag.rsplit("}", 1)[-1]
            if tag == "p":
                p = Paragraph(el, d)
                s = p.style.name.lower() if p.style is not None else ""
                lvl = re.search(r"(\d)", s) if s.startswith(("heading", "überschrift")) else None
                parts.append(("#" * int(lvl.group(1)) + " " if lvl else "") + p.text)
            elif tag == "tbl":
                tb = Table(el, d)
                parts.append(md_table([[c.text for c in row.cells] for row in tb.rows]))
        return "\n\n".join(x for x in parts if x.strip()), len(d.tables)
    if kind == "pptx":
        from pptx import Presentation
        pres = Presentation(path)
        parts, nt = [], 0
        for i, s in enumerate(pres.slides, 1):
            parts.append(f"## Slide {i}")
            for sh in s.shapes:
                if getattr(sh, "has_table", False) and sh.has_table:
                    nt += 1
                    parts.append(md_table([[c.text for c in row.cells] for row in sh.table.rows]))
                elif getattr(sh, "has_text_frame", False) and sh.has_text_frame and sh.text_frame.text.strip():
                    parts.append(sh.text_frame.text)
            if s.has_notes_slide and s.notes_slide.notes_text_frame is not None:
                n = s.notes_slide.notes_text_frame.text.strip()
                if n:
                    parts.append("> Notes: " + n)
        return "\n\n".join(parts), nt
    if kind == "xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        parts = []
        for ws in wb.worksheets:
            rows = [list(r) for r in ws.iter_rows(values_only=True) if any(v not in (None, "") for v in r)]
            parts.append(f"## Sheet {ws.title}\n\n" + md_table(rows))
        wb.close()
        return "\n\n".join(parts), len(parts)
    raise ValueError(kind)


def main() -> None:
    ap = base_parser(__doc__)
    ap.add_argument("--per-stratum", type=int, default=12)
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--save-renders", action="store_true", help="also save rendered PNGs of sampled pages (private)")
    args = ap.parse_args()
    dataset, out, priv, pub = resolve_paths(args)
    log = setup_private_logging(priv, "pass4")
    t_all = Timer()
    inv = {r["file_id"]: r for r in read_csv(priv / "inventory.csv")}
    pages = read_csv(priv / "pdf_pages.csv")
    docs = {d["file_id"]: d for d in read_csv(priv / "pdf_docs.csv")}
    sample_dir = priv / "bench_samples"
    sample_dir.mkdir(exist_ok=True)

    strata = defaultdict(list)
    for p in pages:
        s = stratum(p)
        if s:
            strata[s].append(p)
    rng = random.Random(args.seed)
    chosen = []
    for s, lst in sorted(strata.items()):
        rng.shuffle(lst)
        seen, pick = set(), []
        for p in lst:                       # prefer distinct documents
            if p["file_id"] not in seen:
                pick.append(p)
                seen.add(p["file_id"])
            if len(pick) >= args.per_stratum:
                break
        for p in lst:
            if len(pick) >= args.per_stratum:
                break
            if p not in pick:
                pick.append(p)
        chosen += [(s, p) for p in pick]
    say(f"pass4: strata sizes {{{', '.join(f'{k}: {len(v)}' for k, v in sorted(strata.items()))}}}; benchmarking {len(chosen)} pages")

    rows = []
    for k, (s, p) in enumerate(chosen, 1):
        fid, idx = p["file_id"], int(p["page_index"])
        tag = f"{s}__{fid}_p{idx}"
        rec = {"stratum": s, "file_id": fid, "page_index": idx}
        try:
            rec.update(bench_page(str(dataset / inv[fid]["rel_path"]), idx, args.dpi, sample_dir, tag, args.save_renders))
            rec["status"] = "ok"
        except Exception as e:
            rec["status"] = "failed"
            rec["error"] = err_name(e)
            log.exception("bench failed %s p%d", fid, idx)
        rows.append(rec)
        if k % 20 == 0:
            say(f"  {k}/{len(chosen)} pages")
    write_csv(priv / "bench_pages.csv", rows)

    office_rows = []
    for r in inv.values():
        kind = {"ooxml_docx": "docx", "ooxml_pptx": "pptx", "ooxml_xlsx": "xlsx"}.get(r["format"])
        if not kind:
            continue
        t = Timer()
        rec = {"file_id": r["file_id"], "kind": kind, "size": int(r["size"])}
        try:
            md, nt = office_to_md(kind, str(dataset / r["rel_path"]))
            rec.update(status="ok", seconds=t.s(), md_chars=len(md), tables=nt)
            (sample_dir / f"office__{kind}__{r['file_id']}.md").write_text(md, encoding="utf-8")
        except Exception as e:
            rec.update(status="failed", error=err_name(e), seconds=t.s())
            log.exception("office md failed %s", r["file_id"])
        office_rows.append(rec)
    write_csv(priv / "bench_office.csv", office_rows)

    ok = [r for r in rows if r["status"] == "ok"]
    per = {}
    for s in sorted({r["stratum"] for r in rows}):
        g = [r for r in ok if r["stratum"] == s]
        per[s] = {
            "corpus_pages_in_stratum": len(strata[s]), "sampled": sum(1 for r in rows if r["stratum"] == s),
            "failed": sum(1 for r in rows if r["stratum"] == s and r["status"] != "ok"),
            "pdfium_text_s": describe(r["pdfium_text_s"] for r in g),
            "plumber_text_s": describe(r["plumber_text_s"] for r in g),
            "plumber_tables_s": describe(r["plumber_tables_s"] for r in g),
            "render_s": describe(r["render_s"] for r in g),
            "render_png_kb": describe(r["render_png_kb"] for r in g),
            "embedded_img_decode_s": describe(r["embedded_img_decode_s"] for r in g),
            "chars_pdfium": describe(r["chars_pdfium"] for r in g),
            "chars_plumber": describe(r["chars_plumber"] for r in g),
            "token_seq_similarity": describe(r["token_seq_similarity"] for r in g if r["token_seq_similarity"] != ""),
            "numeric_token_jaccard": describe(r["numeric_token_jaccard"] for r in g if r["numeric_token_jaccard"] != ""),
            "idlike_token_jaccard": describe(r["idlike_token_jaccard"] for r in g if r["idlike_token_jaccard"] != ""),
            "pages_with_tables_found": sum(1 for r in g if r["tables"]),
            "table_empty_cell_ratio": describe(r["table_empty_cell_ratio"] for r in g if r["table_empty_cell_ratio"] != ""),
            "hyphenated_linebreaks_pdfium": sum(r["hyphen_linebreaks_pdfium"] for r in g),
        }

    # corpus-wide estimate: per-page mean time of each stage, weighted by all pages
    def mean(key, g):
        v = [r[key] for r in g]
        return sum(v) / len(v) if v else 0.0

    total_pages = len(pages)
    est = {}
    if ok:
        for key in ("pdfium_text_s", "plumber_text_s", "plumber_tables_s", "render_s", "embedded_img_decode_s"):
            est[key + "_corpus_cpu_minutes"] = round(mean(key, ok) * total_pages / 60, 1)
        est["render_png_storage_GB_at_dpi"] = round(mean("render_png_kb", ok) * total_pages / 2**20, 2)
        est["note"] = ("unweighted mean over the stratified sample x all pages; strata are over-represented "
                       "relative to the corpus, so treat as an order-of-magnitude estimate; divide by workers for wall time")
    summary = {
        "scope": f"sample-based: up to {args.per_stratum} pages per stratum (seed {args.seed}); office conversion over all files",
        "corpus_total_pdf_pages": total_pages,
        "strata": per,
        "corpus_estimates": est,
        "office_to_markdown": {k: {"files": sum(1 for r in office_rows if r["kind"] == k),
                                   "failed": sum(1 for r in office_rows if r["kind"] == k and r["status"] != "ok"),
                                   "seconds": describe(r["seconds"] for r in office_rows if r["kind"] == k),
                                   "md_chars": describe(r.get("md_chars") for r in office_rows if r["kind"] == k and r["status"] == "ok")}
                               for k in ("docx", "pptx", "xlsx")},
        "metrics": {"token_seq_similarity": "difflib ratio of whitespace tokens (first 4000) pypdfium2 vs pdfplumber; low = reading-order/spacing disagreement",
                    "numeric_token_jaccard": "overlap of numeric tokens between extractors; <1 means a number was split/merged/lost by one of them",
                    "idlike_token_jaccard": "same for identifier-like tokens",
                    "caveat": "agreement is not accuracy; ground truth needs manual review of private/bench_samples"},
        "dpi": args.dpi,
        "performance": {"wall_seconds": t_all.s(), "peak_rss_mb": peak_rss_mb()},
    }
    write_private_json(priv / "pass4_stats_private.json", summary)
    write_public_json(pub, priv, dataset, "pass4_summary.json", summary)
    say(f"pass4 done in {t_all.s():.0f} s ({len(ok)}/{len(rows)} pages ok, {len(office_rows)} office files)")


if __name__ == "__main__":
    main()
