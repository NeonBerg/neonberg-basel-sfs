"""Pass 3 — standalone images, spreadsheets, Word, PowerPoint, TXT and SRT transcripts.

Images (Pillow): measured pixel dimensions, mode, EXIF/ICC/DPI presence, decode check,
  64-bit dHash near-duplicate groups (Hamming <= threshold), coarse visual-type heuristic,
  and evidence-based association signals with PDFs:
    - same directory as a PDF
    - shares an identifier-like name token with a PDF file name
    - an identifier-like name token occurs in PDF text (requires pass 2 private/pdf_idtokens.jsonl)
XLSX (openpyxl): sheets, dimensions, filled cells, merged ranges, formulas, header-row guess,
  identifier-like columns, numeric columns, unit-bearing headers, missing values, images/charts.
DOCX (python-docx): paragraphs, heading styles, tables, inline images, media parts, tracked changes, comments.
PPTX (python-pptx): slides, text, tables, pictures, charts, notes, media parts.
TXT / SRT: encoding, size, cues and duration (SRT), txt/srt pairing, language.

Private: private/images.csv, private/image_near_dups.csv, private/image_pdf_links.csv,
         private/xlsx_sheets.csv, private/docx.csv, private/pptx.csv, private/transcripts.csv
Public:  public/pass3_summary.json

Usage:
  python -I src/data_processing/investigation/pass3_other.py --dataset <root> --out <private_out> [--workers 3]
"""
from __future__ import annotations

import json
import re
import sys
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (Timer, base_parser, counter, describe, detect_language, err_name, histogram,  # noqa: E402
                    id_like_tokens, peak_rss_mb, read_csv, resolve_paths, say, setup_private_logging,
                    write_csv, write_private_json, write_public_json)

UNIT_RE = re.compile(r"(\[|\(|\s|^)(mm|cm|m|µm|um|in|inch|kn|n|nm|n·m|mpa|gpa|kg|g|°c|°|%|hrc|hv|bar|kpa|pcs|stk|st\.)(\]|\)|\s|$|/)",
                     re.IGNORECASE)
_PRIV: Path | None = None


def _init_worker(priv: str) -> None:
    global _PRIV
    _PRIV = Path(priv)
    setup_private_logging(_PRIV, "pass3_worker")


# --------------------------------------------------------------------------- images
def analyze_image(task: dict) -> dict:
    import logging
    from PIL import Image, ImageOps

    log = logging.getLogger("pass3.img")
    t = Timer()
    rec = {"file_id": task["file_id"], "status": "ok", "error": ""}
    path = task["path"]
    try:
        with Image.open(path) as im:
            rec.update(format=im.format, width=im.width, height=im.height, mode=im.mode,
                       progressive=bool(im.info.get("progressive") or im.info.get("progression")),
                       has_icc=bool(im.info.get("icc_profile")), dpi=str(im.info.get("dpi", "")))
            exif = im.getexif()
            rec["has_exif"] = len(exif) > 0
            rec["exif_orientation"] = exif.get(0x0112, "")
            rec["exif_has_camera"] = bool(exif.get(0x010F) or exif.get(0x0110))
            rec["exif_software"] = str(exif.get(0x0131, ""))[:60]           # private only
            try:
                gps = exif.get_ifd(0x8825)
                rec["exif_has_gps"] = len(gps) > 0
            except Exception:
                rec["exif_has_gps"] = False
            dt = str(exif.get(0x0132, ""))
            rec["exif_year"] = dt[:4] if dt[:2] in ("19", "20") else ""
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            im.draft("RGB", (max(1, im.width // 8), max(1, im.height // 8)))  # fast reduced decode (also detects truncation)
            im = ImageOps.exif_transpose(im).convert("RGB")
            small = im.resize((128, 128))
            g = small.convert("L").resize((9, 8))
            px = list(g.getdata())
            bits = 0
            for r in range(8):
                for c in range(8):
                    bits = (bits << 1) | (1 if px[r * 9 + c] > px[r * 9 + c + 1] else 0)
            rec["dhash"] = f"{bits:016x}"
            data = list(small.getdata())
            n = len(data)
            white = sum(1 for (r, gg, b) in data if r > 235 and gg > 235 and b > 235) / n
            quant = len({(r >> 5, gg >> 5, b >> 5) for (r, gg, b) in data})
            sat = sum(max(p) - min(p) for p in data) / n / 255
            mean_rgb = [round(sum(p[k] for p in data) / n) for k in range(3)]
            rec.update(white_frac=round(white, 3), quant_colors=quant, mean_saturation=round(sat, 3),
                       mean_rgb=",".join(map(str, mean_rgb)))
            if white > 0.55 and quant <= 24 and sat < 0.08:
                vt = "line_drawing_or_diagram_like"
            elif white > 0.30:
                vt = "object_on_white_background_like"
            else:
                vt = "full_scene_photo_like"
            rec["visual_type_heuristic"] = vt
    except Exception as e:
        rec["status"] = "decode_failed"
        rec["error"] = err_name(e)
        log.exception("image failed %s", task["file_id"])
    rec.update(seconds=t.s(), peak_rss_mb=peak_rss_mb())
    return rec


# --------------------------------------------------------------------------- xlsx
def analyze_xlsx(path: str, fid: str, log) -> list[dict]:
    import openpyxl

    out = []
    wb = openpyxl.load_workbook(path, data_only=False)
    for ws in wb.worksheets:
        rec = {"file_id": fid, "sheet_index": wb.worksheets.index(ws), "sheet_title": ws.title,  # title private
               "state": ws.sheet_state, "max_row": ws.max_row, "max_col": ws.max_column,
               "merged_ranges": len(ws.merged_cells.ranges), "images": len(getattr(ws, "_images", [])),
               "charts": len(getattr(ws, "_charts", [])), "data_validations": len(ws.data_validations.dataValidation),
               "autofilter": bool(ws.auto_filter.ref), "freeze_panes": bool(ws.freeze_panes)}
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        filled = formulas = 0
        for r in rows:
            for v in r:
                if v is not None and str(v).strip() != "":
                    filled += 1
                    if isinstance(v, str) and v.startswith("="):
                        formulas += 1
        rec.update(filled_cells=filled, formula_cells=formulas)
        ncols = max((len(r) for r in rows), default=0)
        # header guess: first row (within 30) where >=50% of used cols are non-numeric strings
        used_cols = [c for c in range(ncols) if any(c < len(r) and r[c] not in (None, "") for r in rows)]
        hdr = None
        for i, r in enumerate(rows[:30]):
            strs = sum(1 for c in used_cols if c < len(r) and isinstance(r[c], str) and r[c].strip()
                       and not re.fullmatch(r"[\d.,\s]+", r[c]))
            if used_cols and strs >= max(2, 0.5 * len(used_cols)):
                hdr = i
                break
        rec["header_row_guess"] = "" if hdr is None else hdr + 1
        depth = 0
        if hdr is not None:
            depth = 1
            j = hdr + 1
            while j < min(len(rows), hdr + 4):
                r = rows[j]
                strs = sum(1 for c in used_cols if c < len(r) and isinstance(r[c], str) and r[c].strip())
                nums = sum(1 for c in used_cols if c < len(r) and isinstance(r[c], (int, float)))
                if strs >= 0.5 * len(used_cols) and nums == 0:
                    depth += 1
                    j += 1
                else:
                    break
        rec["header_depth_guess"] = depth
        body = rows[(hdr + depth) if hdr is not None else 0:]
        rec["data_rows"] = sum(1 for r in body if any(v not in (None, "") for v in r))
        idcols = numcols = unitcols = 0
        missing = total = 0
        header_cells = []
        if hdr is not None:
            for k in range(hdr, hdr + depth):
                header_cells.append(rows[k])
        for c in used_cols:
            vals = [r[c] if c < len(r) else None for r in body]
            nonempty = [v for v in vals if v not in (None, "")]
            total += len(vals)
            missing += len(vals) - len(nonempty)
            if not nonempty:
                continue
            if sum(1 for v in nonempty if isinstance(v, (int, float))) >= 0.8 * len(nonempty):
                numcols += 1
            sv = [str(v).strip() for v in nonempty]
            idish = sum(1 for v in sv if id_like_tokens(v) and len(v) <= 40)
            if len(sv) >= 3 and idish >= 0.8 * len(sv) and len(set(sv)) >= 0.9 * len(sv):
                idcols += 1
            htxt = " ".join(str(hr[c]) for hr in header_cells if c < len(hr) and hr[c] is not None)
            if htxt and UNIT_RE.search(htxt):
                unitcols += 1
        rec.update(used_cols=len(used_cols), id_like_columns=idcols, numeric_columns=numcols,
                   unit_header_columns=unitcols, missing_ratio=round(missing / total, 3) if total else "")
        sample = " ".join(str(v) for r in body[:200] for v in r if isinstance(v, str))
        rec["lang"] = detect_language(sample) or ""
        out.append(rec)
    wb.close()
    return out


# --------------------------------------------------------------------------- docx / pptx
def _zip_stats(path: str) -> dict:
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        media = [n for n in names if "/media/" in n]
        xml = ""
        if "word/document.xml" in names:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
        return {"media_parts": len(media),
                "media_types": counter(Path(n).suffix.lower() for n in media),
                "embedded_objects": sum(1 for n in names if "/embeddings/" in n),
                "has_comments": any(n.endswith("comments.xml") for n in names),
                "tracked_insertions": xml.count("<w:ins "), "tracked_deletions": xml.count("<w:del ")}


def analyze_docx(path: str, fid: str) -> dict:
    import docx

    d = docx.Document(path)
    paras = d.paragraphs
    styles = [(p.style.name if p.style is not None else "") for p in paras]
    text = "\n".join(p.text for p in paras)
    tables = d.tables
    zs = _zip_stats(path)
    return {"file_id": fid, "paragraphs": len(paras), "nonempty_paragraphs": sum(1 for p in paras if p.text.strip()),
            "heading_paragraphs": sum(1 for s in styles if s.lower().startswith(("heading", "überschrift", "titre", "titolo"))),
            "title_paragraphs": sum(1 for s in styles if s.lower() in ("title", "titel", "titre", "titolo")),
            "list_paragraphs": sum(1 for s in styles if "list" in s.lower() or "liste" in s.lower()),
            "tables": len(tables), "table_rows": sum(len(t.rows) for t in tables),
            "max_table_cols": max((len(t.columns) for t in tables), default=0),
            "nested_tables": sum(1 for t in tables for row in t.rows for c in row.cells if c.tables),
            "inline_images": len(d.inline_shapes), "sections": len(d.sections),
            "header_footer_text": any(s.header.paragraphs and any(p.text.strip() for p in s.header.paragraphs) for s in d.sections),
            "chars": sum(1 for c in text if not c.isspace()),
            "table_chars": sum(1 for t in tables for row in t.rows for c in row.cells for ch in c.text if not ch.isspace()),
            "lang": detect_language(text) or "", **{k: (json.dumps(v) if isinstance(v, dict) else v) for k, v in zs.items()}}


def analyze_pptx(path: str, fid: str) -> dict:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    pres = Presentation(path)
    n_shapes = n_tables = n_pics = n_charts = n_groups = notes = 0
    chars = 0
    slide_chars = []
    texts = []

    def walk(shapes):
        nonlocal n_shapes, n_tables, n_pics, n_charts, n_groups
        c = 0
        for sh in shapes:
            n_shapes += 1
            if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
                n_groups += 1
                c += walk(sh.shapes)
                continue
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                n_pics += 1
            if getattr(sh, "has_chart", False) and sh.has_chart:
                n_charts += 1
            if getattr(sh, "has_table", False) and sh.has_table:
                n_tables += 1
                for row in sh.table.rows:
                    for cell in row.cells:
                        c += sum(1 for ch in cell.text if not ch.isspace())
                        texts.append(cell.text)
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                c += sum(1 for ch in sh.text_frame.text if not ch.isspace())
                texts.append(sh.text_frame.text)
        return c

    for s in pres.slides:
        sc = walk(s.shapes)
        slide_chars.append(sc)
        chars += sc
        if s.has_notes_slide and s.notes_slide.notes_text_frame is not None and s.notes_slide.notes_text_frame.text.strip():
            notes += 1
    zs = _zip_stats(path)
    return {"file_id": fid, "slides": len(pres.slides), "shapes": n_shapes, "groups": n_groups, "tables": n_tables,
            "pictures": n_pics, "charts": n_charts, "slides_with_notes": notes, "chars": chars,
            "slides_low_text(<20 chars)": sum(1 for c in slide_chars if c < 20),
            "lang": detect_language("\n".join(texts)) or "",
            **{k: (json.dumps(v) if isinstance(v, dict) else v) for k, v in zs.items()}}


# --------------------------------------------------------------------------- transcripts
SRT_TS = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})")


def analyze_text(path: str, fid: str, ext: str) -> dict:
    raw = open(path, "rb").read()
    enc = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8"
    try:
        txt = raw.decode(enc)
    except UnicodeDecodeError:
        enc = "cp1252"
        txt = raw.decode(enc, "replace")
    rec = {"file_id": fid, "ext": ext, "encoding": enc, "chars": sum(1 for c in txt if not c.isspace()),
           "lines": txt.count("\n") + 1, "crlf": "\r\n" in txt}
    if ext == ".srt" or SRT_TS.search(txt[:2000]):
        ts = SRT_TS.findall(txt)
        rec["srt_cues"] = len(ts)
        if ts:
            h, m, s, ms = ts[-1][4:]
            rec["duration_s"] = int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
        body = "\n".join(l for l in txt.splitlines() if l.strip() and not SRT_TS.search(l) and not l.strip().isdigit())
    else:
        rec["has_timestamps"] = bool(re.search(r"\b\d{1,2}:\d{2}(:\d{2})?\b", txt[:5000]))
        body = txt
    rec["text_chars_excl_timing"] = sum(1 for c in body if not c.isspace())
    rec["lang"] = detect_language(body) or ""
    return rec


def analyze_office(task: dict) -> dict:
    import logging

    log = logging.getLogger("pass3.office")
    t = Timer()
    kind, path, fid = task["kind"], task["path"], task["file_id"]
    try:
        if kind == "xlsx":
            res = {"kind": kind, "rows": analyze_xlsx(path, fid, log), "status": "ok"}
        elif kind == "docx":
            res = {"kind": kind, "rows": [analyze_docx(path, fid)], "status": "ok"}
        elif kind == "pptx":
            res = {"kind": kind, "rows": [analyze_pptx(path, fid)], "status": "ok"}
        else:
            res = {"kind": kind, "rows": [analyze_text(path, fid, task["ext"])], "status": "ok"}
    except Exception as e:
        log.exception("%s failed %s", kind, fid)
        res = {"kind": kind, "rows": [{"file_id": fid, "status": "failed", "error": err_name(e)}], "status": "failed"}
    for r in res["rows"]:
        r.setdefault("status", "ok")
        r["seconds"] = t.s()
        r["peak_rss_mb"] = peak_rss_mb()
    return res


# --------------------------------------------------------------------------- main
def _hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def _name_tokens(name: str) -> set[str]:
    return {t.lower() for t in id_like_tokens(Path(name).stem.replace("_", " "))}


def main() -> None:
    ap = base_parser(__doc__)
    ap.add_argument("--dhash-threshold", type=int, default=6)
    ap.add_argument("--colour-threshold", type=int, default=12, help="max per-channel mean-RGB difference for near-duplicates")
    args = ap.parse_args()
    dataset, out, priv, pub = resolve_paths(args)
    log = setup_private_logging(priv, "pass3")
    t = Timer()
    inv = read_csv(priv / "inventory.csv")
    content = [r for r in inv if r["is_disclaimer"] != "True"]

    img_rows = [r for r in content if r["format"] in ("jpeg", "png", "gif", "tiff", "webp")]
    office = []
    for r in content:
        kind = {"ooxml_xlsx": "xlsx", "ooxml_docx": "docx", "ooxml_pptx": "pptx"}.get(r["format"])
        if kind is None and r["format"].startswith("text"):
            kind = "text"
        if kind:
            office.append({"kind": kind, "path": str(dataset / r["rel_path"]), "file_id": r["file_id"], "ext": r["ext"]})
    say(f"pass3: {len(img_rows)} standalone images, {len(office)} office/text files, {args.workers} workers")

    with ProcessPoolExecutor(max_workers=args.workers, initializer=_init_worker, initargs=(str(priv),)) as ex:
        imgs = list(ex.map(analyze_image, [{"path": str(dataset / r["rel_path"]), "file_id": r["file_id"]} for r in img_rows]))
        say(f"  images done ({t.s():.0f} s)")
        offs = list(ex.map(analyze_office, office))
        say(f"  office/text done ({t.s():.0f} s)")

    inv_by_id = {r["file_id"]: r for r in inv}
    for rec in imgs:
        rec["rel_path"] = inv_by_id[rec["file_id"]]["rel_path"]
    write_csv(priv / "images.csv", imgs)

    # near-duplicates (excluding exact duplicates, which pass 1 reports)
    ok_imgs = [r for r in imgs if r.get("dhash")]
    sha = {r["file_id"]: inv_by_id[r["file_id"]]["sha256"] for r in ok_imgs}
    parent = {r["file_id"]: r["file_id"] for r in ok_imgs}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    near_pairs = []
    for i in range(len(ok_imgs)):
        for j in range(i + 1, len(ok_imgs)):
            a, b = ok_imgs[i], ok_imgs[j]
            if sha[a["file_id"]] == sha[b["file_id"]]:
                continue
            d = _hamming(a["dhash"], b["dhash"])
            ca = [int(x) for x in a["mean_rgb"].split(",")]
            cb = [int(x) for x in b["mean_rgb"].split(",")]
            cdist = max(abs(x - y) for x, y in zip(ca, cb))
            if d <= args.dhash_threshold:
                same_colour = cdist <= args.colour_threshold
                near_pairs.append({"a": a["rel_path"], "b": b["rel_path"], "hamming": d, "colour_dist": cdist,
                                   "kind": "near_duplicate" if same_colour else "same_shape_different_colour"})
                if not same_colour:
                    continue
                parent[find(a["file_id"])] = find(b["file_id"])
    groups = defaultdict(list)
    for r in ok_imgs:
        groups[find(r["file_id"])].append(r)
    near_groups = [g for g in groups.values() if len({sha[x["file_id"]] for x in g}) > 1]
    write_csv(priv / "image_near_dups.csv", near_pairs, ["a", "b", "hamming", "colour_dist", "kind"])

    # image <-> PDF association signals
    pdfs = [r for r in inv if r["format"].startswith("pdf")]
    pdf_dirs = {str(Path(r["rel_path"]).parent) for r in pdfs}
    pdf_name_tokens = defaultdict(set)
    for r in pdfs:
        for tk in _name_tokens(r["name"]):
            pdf_name_tokens[tk].add(r["file_id"])
    text_tok_docs = defaultdict(set)
    tok_file = priv / "pdf_idtokens.jsonl"
    have_text_tokens = tok_file.exists()
    if have_text_tokens:
        with open(tok_file, encoding="utf-8") as f:
            for line in f:
                o = json.loads(line)
                for tk in o["tokens"]:
                    text_tok_docs[tk.lower()].add(o["file_id"])
    links = []
    sig = {"in_dir_with_pdf": 0, "in_top_dir_with_pdf": 0, "name_has_id_like_token": 0,
           "name_token_matches_pdf_name": 0, "name_token_found_in_pdf_text": 0, "any_evidence_link": 0}
    pdf_top = {r["top_dir"] for r in pdfs}
    for r in img_rows:
        parent_dir = str(Path(r["rel_path"]).parent)
        toks = _name_tokens(r["name"])
        a = parent_dir in pdf_dirs
        b = r["top_dir"] in pdf_top
        c = bool(toks)
        dn = set().union(*(pdf_name_tokens.get(tk, set()) for tk in toks)) if toks else set()
        dt = set().union(*(text_tok_docs.get(tk, set()) for tk in toks)) if toks else set()
        sig["in_dir_with_pdf"] += a
        sig["in_top_dir_with_pdf"] += b
        sig["name_has_id_like_token"] += c
        sig["name_token_matches_pdf_name"] += bool(dn)
        sig["name_token_found_in_pdf_text"] += bool(dt)
        sig["any_evidence_link"] += bool(dn or dt)
        links.append({"image": r["rel_path"], "same_dir_pdf": a, "pdfs_by_name_token": len(dn),
                      "pdfs_by_text_token": len(dt), "tokens": " ".join(sorted(toks))})
    write_csv(priv / "image_pdf_links.csv", links)

    # office outputs
    by_kind = defaultdict(list)
    for o in offs:
        by_kind[o["kind"]].extend(o["rows"])
    for k, rows in by_kind.items():
        for r in rows:
            r["rel_path"] = inv_by_id.get(r["file_id"], {}).get("rel_path", "")
        write_csv(priv / {"xlsx": "xlsx_sheets.csv", "docx": "docx.csv", "pptx": "pptx.csv", "text": "transcripts.csv"}[k], rows)

    xs = [r for r in by_kind.get("xlsx", []) if r.get("status") == "ok"]
    dx = [r for r in by_kind.get("docx", []) if r.get("status") == "ok"]
    px = [r for r in by_kind.get("pptx", []) if r.get("status") == "ok"]
    tx = [r for r in by_kind.get("text", []) if r.get("status") == "ok"]
    txt_stems = defaultdict(set)
    for o in office:
        if o["kind"] == "text":
            r = inv_by_id[o["file_id"]]
            txt_stems[(str(Path(r["rel_path"]).parent), Path(r["name"]).stem.lower())].add(r["ext"])

    def _media_sum(rows):
        tot = defaultdict(int)
        for r in rows:
            for k, v in json.loads(r.get("media_types") or "{}").items():
                tot[k] += v
        return dict(tot)

    mp = [r["width"] * r["height"] / 1e6 for r in imgs if r.get("width")]
    summary = {
        "scope": "corpus-wide measurement (all standalone images, spreadsheets, Word, PowerPoint, TXT/SRT files); disclaimer excluded",
        "images": {
            "files": len(imgs), "status": counter(r["status"] for r in imgs),
            "format": counter(r.get("format") for r in imgs), "mode": counter(r.get("mode") for r in imgs),
            "width_px": describe(r.get("width") for r in imgs if r.get("width")),
            "height_px": describe(r.get("height") for r in imgs if r.get("height")),
            "megapixels": describe(mp),
            "megapixels_histogram": histogram(mp, [0.5, 1, 2, 5, 10, 20, 40]),
            "orientation": counter("landscape" if r["width"] > r["height"] else "portrait" if r["width"] < r["height"] else "square"
                                   for r in imgs if r.get("width")),
            "progressive_jpeg": sum(1 for r in imgs if r.get("progressive")),
            "with_exif": sum(1 for r in imgs if r.get("has_exif")),
            "with_camera_exif": sum(1 for r in imgs if r.get("exif_has_camera")),
            "with_gps_exif": sum(1 for r in imgs if r.get("exif_has_gps")),
            "exif_orientation_tag": counter(str(r.get("exif_orientation")) for r in imgs if r.get("exif_orientation") not in ("", None)),
            "with_icc_profile": sum(1 for r in imgs if r.get("has_icc")),
            "exif_year": counter(r.get("exif_year") for r in imgs if r.get("exif_year")),
            "visual_type_heuristic": counter(r.get("visual_type_heuristic") for r in imgs if r.get("visual_type_heuristic")),
            "visual_type_method": "128px thumbnail: white-pixel fraction, quantised colour count, mean saturation; coarse heuristic, not a classifier",
            "near_duplicates": {"method": f"64-bit dHash on 9x8 grayscale, Hamming <= {args.dhash_threshold}, and mean RGB within "
                                          f"{args.colour_threshold}/255 per channel; exact (SHA-256) duplicates excluded",
                                "pairs": sum(1 for p in near_pairs if p["kind"] == "near_duplicate"),
                                "same_shape_different_colour_pairs": sum(1 for p in near_pairs if p["kind"] != "near_duplicate"),
                                "groups": len(near_groups),
                                "images_in_groups": sum(len(g) for g in near_groups)},
            "pdf_association_signals": {**sig, "pdf_text_tokens_available": have_text_tokens,
                                        "note": "signals only; a link is evidence when an identifier-like name token "
                                                "(>=5 chars, >=1 digit) matches a PDF name or PDF text token"},
            "seconds_per_image": describe(r.get("seconds") for r in imgs),
        },
        "xlsx": {
            "workbooks": len({r["file_id"] for r in by_kind.get("xlsx", [])}),
            "failed": sum(1 for r in by_kind.get("xlsx", []) if r.get("status") != "ok"),
            "sheets": len(xs), "hidden_sheets": sum(1 for r in xs if r.get("state") != "visible"),
            "sheets_per_workbook": describe(list(counter(r["file_id"] for r in xs).values())),
            "max_row": describe(r["max_row"] for r in xs), "max_col": describe(r["max_col"] for r in xs),
            "used_cols": describe(r["used_cols"] for r in xs), "data_rows": describe(r["data_rows"] for r in xs),
            "filled_cells_total": sum(r["filled_cells"] for r in xs),
            "sheets_with_merged_cells": sum(1 for r in xs if r["merged_ranges"]),
            "merged_ranges_total": sum(r["merged_ranges"] for r in xs),
            "sheets_with_formulas": sum(1 for r in xs if r["formula_cells"]),
            "sheets_with_images_or_charts": sum(1 for r in xs if r["images"] or r["charts"]),
            "header_row_guess": counter(str(r["header_row_guess"]) if r["header_row_guess"] != "" else "none" for r in xs),
            "header_depth_guess": counter(r["header_depth_guess"] for r in xs),
            "sheets_with_id_like_column": sum(1 for r in xs if r["id_like_columns"]),
            "id_like_columns_total": sum(r["id_like_columns"] for r in xs),
            "numeric_columns_total": sum(r["numeric_columns"] for r in xs),
            "unit_bearing_header_columns_total": sum(r["unit_header_columns"] for r in xs),
            "missing_ratio_in_used_range": describe(r["missing_ratio"] for r in xs if r["missing_ratio"] != ""),
            "sheets_with_autofilter": sum(1 for r in xs if r["autofilter"]),
            "language": counter(r["lang"] or "undetected" for r in xs),
            "method": "header = first of 30 rows with >=50% non-numeric strings over used columns; id-like column = >=80% "
                      "identifier-like values and >=90% unique; heuristics",
        },
        "docx": {
            "files": len(by_kind.get("docx", [])), "failed": len(by_kind.get("docx", [])) - len(dx),
            "chars": describe(r["chars"] for r in dx), "table_chars_share": (round(sum(r["table_chars"] for r in dx) / max(1, sum(r["chars"] for r in dx)), 3)),
            "with_heading_styles": sum(1 for r in dx if r["heading_paragraphs"]),
            "tables_total": sum(r["tables"] for r in dx), "docs_with_tables": sum(1 for r in dx if r["tables"]),
            "nested_tables": sum(r["nested_tables"] for r in dx),
            "inline_images_total": sum(r["inline_images"] for r in dx), "media_types": _media_sum(dx),
            "with_tracked_changes": sum(1 for r in dx if r["tracked_insertions"] or r["tracked_deletions"]),
            "with_comments": sum(1 for r in dx if r["has_comments"]),
            "embedded_objects": sum(r["embedded_objects"] for r in dx),
            "language": counter(r["lang"] or "undetected" for r in dx),
        },
        "pptx": {
            "files": len(by_kind.get("pptx", [])), "failed": len(by_kind.get("pptx", [])) - len(px),
            "slides": describe(r["slides"] for r in px), "slides_total": sum(r["slides"] for r in px),
            "chars": describe(r["chars"] for r in px),
            "low_text_slides_total": sum(r["slides_low_text(<20 chars)"] for r in px),
            "tables_total": sum(r["tables"] for r in px), "pictures_total": sum(r["pictures"] for r in px),
            "charts_total": sum(r["charts"] for r in px), "slides_with_notes_total": sum(r["slides_with_notes"] for r in px),
            "media_types": _media_sum(px), "embedded_objects": sum(r["embedded_objects"] for r in px),
            "language": counter(r["lang"] or "undetected" for r in px),
        },
        "transcripts": {
            "files": len(by_kind.get("text", [])), "failed": len(by_kind.get("text", [])) - len(tx),
            "by_ext": counter(r["ext"] for r in tx), "encoding": counter(r["encoding"] for r in tx),
            "chars_excl_timing": describe(r["text_chars_excl_timing"] for r in tx),
            "srt_cues": describe(r.get("srt_cues") for r in tx if r.get("srt_cues") is not None),
            "srt_duration_minutes": describe(r["duration_s"] / 60 for r in tx if r.get("duration_s")),
            "txt_with_timestamps": sum(1 for r in tx if r.get("has_timestamps")),
            "txt_srt_pairs_same_dir_same_stem": sum(1 for v in txt_stems.values() if {".txt", ".srt"} <= v),
            "language": counter(r["lang"] or "undetected" for r in tx),
        },
        "performance": {"wall_seconds": t.s(), "workers": args.workers,
                        "office_seconds": describe(r.get("seconds") for o in offs for r in o["rows"]),
                        "worker_peak_rss_mb": describe([r.get("peak_rss_mb") for r in imgs] + [r.get("peak_rss_mb") for o in offs for r in o["rows"]])},
    }
    write_private_json(priv / "pass3_stats_private.json", summary)
    write_public_json(pub, priv, dataset, "pass3_summary.json", summary)
    say(f"pass3 done in {t.s():.0f} s")


if __name__ == "__main__":
    main()
