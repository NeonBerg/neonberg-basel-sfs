"""Consolidate passes 1-3 into a per-category (top-level directory) table.

For each top-level directory (public label D01..Dnn):
  files/formats/bytes, unique files, PDF pages and page classes, table/multi-column signals,
  languages, generic document-type counts (multilingual keyword rules on path + first 2 PDF pages,
  evaluated locally), image statistics, cross-category relationships (exact duplicates,
  image-name -> PDF-text identifier links, shared identifier-like tokens), difficulty score,
  recommended extraction method and an effort estimate used for the two-person split.

Private: private/category_report.md (real folder names), private/category_table.csv
Public:  public/category_summary.json (labels only)

Usage:
  python -I src/data_processing/investigation/build_category_report.py --dataset <root> --out <private_out>
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (Timer, base_parser, counter, id_like_tokens, read_csv, resolve_paths, say,  # noqa: E402
                    setup_private_logging, write_csv, write_private_json, write_public_json)

# priority-ordered generic document types; patterns are matched case-insensitively
DOC_TYPES = [
    ("declaration_of_performance", r"declaration of performance|leistungserkl[äa]rung|d[ée]claration des performances|"
                                   r"dichiarazione di prestazione|suoritustasoilmoitus|\bdop\b"),
    ("european_technical_assessment", r"european technical assessment|europ[äa]ische technische bewertung|"
                                      r"[ée]valuation technique europ[ée]enne|valutazione tecnica europea|\beta[-\s]?\d{2}/\d{3,4}"),
    ("safety_data_sheet", r"safety data sheet|sicherheitsdatenblatt|fiche de donn[ée]es de s[ée]curit[ée]|"
                          r"scheda (dei dati )?di sicurezza|k[äa]ytt[öo]turvallisuustiedote|\bsds\b|\bmsds\b"),
    ("environmental_compliance", r"environmental product declaration|umwelt-?produktdeklaration|\bepd\b|\breach\b|\brohs\b|"
                                 r"conflict minerals|d[ée]claration environnementale"),
    ("certificate_approval_test_report", r"certificat|zertifikat|certificate|certificato|sertifikaatti|zulassung|\babz\b|approval|"
                                         r"agr[ée]ment|test report|pr[üu]fbericht|rapport d'essai|rapporto di prova|"
                                         r"\bfm\b approv|icc-es|\bul\b listed|avis technique|konformit[äa]t|conformity"),
    ("installation_instructions", r"installation|montage|mounting|assembly instruction|anleitung|instructions?\b|"
                                  r"mode d'emploi|notice de pose|istruzioni|asennus|user manual|bedienungsanleitung|operating"),
    ("design_calculation_guide", r"design guide|bemessung|calculation|berechnung|planning guide|planungshilfe|"
                                 r"dimensionnement|dimensionamento|load table|lasttabelle"),
    ("technical_data_sheet", r"data ?sheet|datenblatt|fiche technique|fiche produit|scheda tecnica|tekninen|"
                             r"product information|produktinformation|technical data|technische daten|donn[ée]es techniques|"
                             r"dati tecnici|tds\b"),
    ("catalogue_brochure", r"catalog|katalog|catalogo|brochure|brosch[üu]re|flyer|prospekt|leaflet|esite|overview|[üu]bersicht|"
                           r"product range|sortiment|gamme"),
    ("training_material", r"training|schulung|formation|webinar|tutorial|e-?learning|video"),
    ("price_commercial", r"price ?list|preisliste|tarif|listino"),
]
DOC_RES = [(n, re.compile(p, re.IGNORECASE)) for n, p in DOC_TYPES]
STRONG_TOKEN = re.compile(r"^(?=.*\d)(?=.*[A-Za-z]).{5,}$|^\d{6,}$")


def classify(text: str) -> str | None:
    for name, rx in DOC_RES:
        if rx.search(text):
            return name
    return None


def first_pages_text(path: str, n: int = 2) -> str:
    import pypdfium2 as pdfium
    try:
        pdf = pdfium.PdfDocument(path)
    except Exception:
        return ""
    try:
        out = []
        for i in range(min(n, len(pdf))):
            pg = pdf[i]
            tp = pg.get_textpage()
            out.append((tp.get_text_range() or "")[:6000])
            tp.close()
            pg.close()
        return "\n".join(out)
    except Exception:
        return ""
    finally:
        pdf.close()


def as_int(v, default=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


# effort weights per page class / unit (relative person-effort for building + validating extraction)
PAGE_WEIGHT = {"text": 1.0, "fullpage_image_with_text_layer": 2.0, "graphics_low_text": 2.0, "scanned_image_no_text": 4.0,
               "text_garbled": 4.0, "near_blank": 0.2, "blank": 0.1, "text_extraction_failed": 4.0, "page_load_failed": 4.0}
TABLE_EXTRA, MULTICOL_EXTRA = 1.5, 0.75
UNIT_WEIGHT = {".jpg": 1.5, ".xlsx": 6.0, ".docx": 3.0, ".pptx": 4.0, ".txt": 0.5, ".srt": 0.5}


def main() -> None:
    args = base_parser(__doc__).parse_args()
    dataset, out, priv, pub = resolve_paths(args)
    setup_private_logging(priv, "category_report")
    t = Timer()

    inv = read_csv(priv / "inventory.csv")
    inv = [r for r in inv if r["is_disclaimer"] != "True"]
    by_id = {r["file_id"]: r for r in inv}
    dmap = {r["label"]: r["top_dir"] for r in read_csv(priv / "dir_map.csv")}
    docs = {d["file_id"]: d for d in read_csv(priv / "pdf_docs.csv")} if (priv / "pdf_docs.csv").exists() else {}
    pages = read_csv(priv / "pdf_pages.csv") if (priv / "pdf_pages.csv").exists() else []
    imgs = {r["file_id"]: r for r in read_csv(priv / "images.csv")} if (priv / "images.csv").exists() else {}

    # doc_id -> pages ; sha -> analysed doc (pass 2 analysed one copy per hash)
    by_sha_doc = {d["sha256"]: d for d in docs.values()}
    pages_by_doc = defaultdict(list)
    for p in pages:
        pages_by_doc[p["file_id"]].append(p)

    # PDF text tokens per analysed doc
    tok = {}
    if (priv / "pdf_idtokens.jsonl").exists():
        with open(priv / "pdf_idtokens.jsonl", encoding="utf-8") as f:
            for line in f:
                o = json.loads(line)
                tok[o["file_id"]] = {x.lower() for x in o["tokens"] if STRONG_TOKEN.match(x)}

    say(f"category report: classifying {sum(1 for r in inv if r['format'].startswith('pdf'))} PDFs by path + first 2 pages")
    doc_type = {}
    type_source = {}
    for r in inv:
        path_text = r["rel_path"].replace("_", " ").replace("-", " ")
        c = classify(Path(r["rel_path"]).name.replace("_", " ")) or None
        src = "file_name"
        if c is None and r["format"].startswith("pdf"):
            c = classify(first_pages_text(str(dataset / r["rel_path"])))
            src = "pdf_first_pages"
        if c is None:
            c = classify(path_text)
            src = "folder_path"
        if c is None:
            c = {".jpg": "image", ".srt": "training_material", ".txt": "training_material"}.get(r["ext"], "unclassified")
            src = "format_default"
        doc_type[r["file_id"]] = c
        type_source[r["file_id"]] = src

    # exact duplicate overlap between categories
    by_sha = defaultdict(list)
    for r in inv:
        by_sha[r["sha256"]].append(r)
    dup_pairs = defaultdict(int)
    for g in by_sha.values():
        labs = sorted({r["top_dir_label"] for r in g})
        for i in range(len(labs)):
            for j in range(i + 1, len(labs)):
                dup_pairs[(labs[i], labs[j])] += 1

    # image name tokens -> PDF text tokens by category
    pdf_tok_by_label = defaultdict(lambda: defaultdict(set))  # label -> token -> doc ids
    for r in inv:
        if r["format"].startswith("pdf"):
            d = by_sha_doc.get(r["sha256"])
            if d:
                for tk in tok.get(d["file_id"], ()):
                    pdf_tok_by_label[r["top_dir_label"]][tk].add(r["file_id"])
    img_links = defaultdict(int)
    for r in inv:
        if r["ext"] == ".jpg":
            tks = {x.lower() for x in id_like_tokens(Path(r["name"]).stem.replace("_", " ")) if STRONG_TOKEN.match(x)}
            for lab, tmap in pdf_tok_by_label.items():
                if any(tk in tmap for tk in tks):
                    img_links[(r["top_dir_label"], lab)] += 1

    # shared strong identifier tokens between categories (PDF text)
    labels = sorted(pdf_tok_by_label)
    shared = {}
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            a, b = pdf_tok_by_label[labels[i]], pdf_tok_by_label[labels[j]]
            n = len(set(a) & set(b))
            if n:
                shared[f"{labels[i]}~{labels[j]}"] = n

    cats = defaultdict(list)
    for r in inv:
        cats[r["top_dir_label"]].append(r)

    table = []
    for lab in sorted(cats):
        g = cats[lab]
        pdfs = [r for r in g if r["format"].startswith("pdf")]
        an = [by_sha_doc[r["sha256"]] for r in pdfs if r["sha256"] in by_sha_doc]
        pg = [p for d in an for p in pages_by_doc.get(d["file_id"], [])]
        pc = counter(p["page_class"] for p in pg)
        checked = sum(as_int(d.get("pages_checked")) for d in an)
        table_pages = sum(as_int(d.get("pages_with_ruled_tables")) for d in an)
        mc_pages = sum(as_int(d.get("pages_multicolumn_signal")) for d in an)
        n_pages = len(pg)
        table_share = table_pages / checked if checked else 0.0
        mc_share = mc_pages / checked if checked else 0.0
        effort = sum(PAGE_WEIGHT.get(p["page_class"], 1.0) for p in pg)
        effort += n_pages * (table_share * TABLE_EXTRA + mc_share * MULTICOL_EXTRA)
        uniq_sha = {r["sha256"] for r in g}
        dup_elsewhere = sum(1 for r in g if len({x["top_dir_label"] for x in by_sha[r["sha256"]]}) > 1)
        non_pdf_units = 0.0
        for r in g:
            if not r["format"].startswith("pdf"):
                # duplicates of files owned by another category cost almost nothing
                first_owner = min(x["top_dir_label"] for x in by_sha[r["sha256"]])
                w = UNIT_WEIGHT.get(r["ext"], 1.0)
                non_pdf_units += w if first_owner == lab else 0.1
        effort += non_pdf_units
        ocr_pages = pc.get("scanned_image_no_text", 0) + pc.get("text_garbled", 0)
        img_rows = [imgs[r["file_id"]] for r in g if r["file_id"] in imgs]
        mpix = [as_int(i.get("width")) * as_int(i.get("height")) / 1e6 for i in img_rows if i.get("width")]

        # difficulty
        drivers = []
        score = 1
        if n_pages:
            if ocr_pages / n_pages > 0.05:
                score = max(score, 3)
                drivers.append(f"{ocr_pages} pages need OCR/vision")
            if table_share > 0.3:
                score = max(score, 2 if table_share < 0.6 else 3)
                drivers.append(f"ruled tables on {table_share:.0%} of checked pages")
            if mc_share > 0.3:
                score = max(score, 2)
                drivers.append(f"multi-column signal on {mc_share:.0%} of checked pages")
            gfx = pc.get("graphics_low_text", 0) + pc.get("fullpage_image_with_text_layer", 0)
            if gfx / n_pages > 0.2:
                score = max(score, 2)
                drivers.append(f"{gfx / n_pages:.0%} drawing/image-heavy pages")
        exts = counter(r["ext"] for r in g)
        if ".jpg" in exts:
            score = max(score, 2)
            drivers.append("images carry no text; need evidence-based product linking or VLM captions")
        if ".xlsx" in exts:
            drivers.append("spreadsheets: header/merged-cell normalisation")
        if len(exts) >= 4:
            score = max(score, 2)
            drivers.append(f"mixed formats ({len(exts)})")
        diff = {1: "Low", 2: "Medium", 3: "High"}[score]

        methods = []
        if pdfs:
            m = "PDF: pypdfium2 text per page + pdfplumber ruled tables -> Markdown per page (page index + label)"
            if ocr_pages:
                m += f"; {ocr_pages} OCR/vision pages (Tesseract or VLM, not yet approved)"
            methods.append(m)
        if ".jpg" in exts:
            methods.append("JPG: metadata + downscaled derivative; link to products only via ID tokens / folder evidence")
        if ".xlsx" in exts:
            methods.append("XLSX: openpyxl -> one JSONL record per row, header detection, merged-cell fill")
        if ".docx" in exts:
            methods.append("DOCX: python-docx body order -> Markdown (headings, tables)")
        if ".pptx" in exts:
            methods.append("PPTX: python-pptx per slide -> Markdown (+ notes, tables)")
        if ".srt" in exts or ".txt" in exts:
            methods.append("TXT/SRT: dedupe, strip timing, chunk with timestamps")

        rel = []
        for (a, b), n in dup_pairs.items():
            if lab in (a, b):
                rel.append(f"{n} exact dup(s) with {b if a == lab else a}")
        for (a, b), n in img_links.items():
            if a == lab:
                rel.append(f"{n} image(s) whose ID-like name token occurs in {b} PDF text")
            elif b == lab and a != lab:
                rel.append(f"PDF text referenced by {n} image name(s) from {a}")
        top_shared = sorted(((k, v) for k, v in shared.items() if lab in k.split("~")), key=lambda kv: -kv[1])[:3]
        for k, v in top_shared:
            other = [x for x in k.split("~") if x != lab][0]
            rel.append(f"{v} shared ID-like tokens with {other} PDFs")

        table.append({
            "label": lab, "files": len(g), "unique_files": len(uniq_sha), "formats": dict(exts),
            "MB": round(sum(as_int(r["size"]) for r in g) / 2**20, 1),
            "pdf_pages": n_pages, "pages_per_pdf_median": (sorted(as_int(d.get("pages")) for d in an)[len(an) // 2] if an else 0),
            "page_classes": pc, "ruled_table_page_share_sample": round(table_share, 2),
            "multicolumn_page_share_sample": round(mc_share, 2),
            "pdf_text_chars": sum(as_int(p.get("chars")) for p in pg),
            "doc_languages": counter(d.get("lang_doc") or "undetected" for d in an),
            "doc_types": counter(doc_type[r["file_id"]] for r in g),
            "doc_type_evidence": counter(type_source[r["file_id"]] for r in g),
            "images": {"n": len(img_rows), "median_megapixels": round(sorted(mpix)[len(mpix) // 2], 1) if mpix else None,
                       "visual_type": counter(i.get("visual_type_heuristic") for i in img_rows if i.get("visual_type_heuristic"))} if img_rows else None,
            "files_with_exact_copy_in_other_category": dup_elsewhere,
            "relationships": rel, "difficulty": diff, "difficulty_drivers": drivers,
            "recommended_methods": methods, "effort_units": round(effort, 1),
        })

    # sub-category view for the large mixed category: break down by second-level folder (pseudonymous)
    sub = defaultdict(lambda: defaultdict(list))
    for r in inv:
        parts = r["rel_path"].split("/")
        if len(parts) > 2:
            sub[r["top_dir_label"]][parts[1]].append(r)
    sublabels = {}
    sub_tables = {}
    for lab, subs in sub.items():
        if len(cats[lab]) < 100:
            continue
        rows = []
        for k, (name, g) in enumerate(sorted(subs.items()), 1):
            sl = f"{lab}.S{k:02d}"
            sublabels[sl] = f"{dmap[lab]}/{name}"
            an = [by_sha_doc[r["sha256"]] for r in g if r["format"].startswith("pdf") and r["sha256"] in by_sha_doc]
            pg = [p for d in an for p in pages_by_doc.get(d["file_id"], [])]
            rows.append({"label": sl, "files": len(g), "formats": counter(r["ext"] for r in g),
                         "MB": round(sum(as_int(r["size"]) for r in g) / 2**20, 1), "pdf_pages": len(pg),
                         "page_classes": counter(p["page_class"] for p in pg),
                         "doc_types": counter(doc_type[r["file_id"]] for r in g)})
        direct = [r for r in cats[lab] if len(r["rel_path"].split("/")) == 2]
        if direct:
            rows.append({"label": f"{lab}.(files directly in folder)", "files": len(direct), "formats": counter(r["ext"] for r in direct)})
        sub_tables[lab] = rows

    summary = {
        "scope": "corpus-wide; PDF statistics from pass 2 (one analysed copy per hash); table/multi-column shares from the "
                 "pdfplumber page sample; document types from multilingual keyword rules on file name, then first 2 PDF pages, "
                 "then folder path (heuristic, evaluated locally)",
        "categories": table,
        "large_category_subfolders": sub_tables,
        "cross_category": {"exact_duplicate_files_by_pair": {f"{a}~{b}": n for (a, b), n in sorted(dup_pairs.items())},
                           "image_name_token_in_pdf_text": {f"{a}->{b}": n for (a, b), n in sorted(img_links.items())},
                           "shared_strong_id_tokens_between_pdf_categories": dict(sorted(shared.items(), key=lambda kv: -kv[1])[:30])},
        "effort_model": {"page_weights": PAGE_WEIGHT, "table_extra_per_page_x_share": TABLE_EXTRA,
                         "multicolumn_extra_per_page_x_share": MULTICOL_EXTRA, "unit_weights_non_pdf": UNIT_WEIGHT,
                         "note": "relative units for planning only; duplicates owned by another category weigh 0.1"},
        "runtime_seconds": t.s(),
    }
    write_private_json(priv / "category_stats_private.json", {**summary, "label_to_folder": dmap, "sublabel_to_folder": sublabels})
    write_public_json(pub, priv, dataset, "category_summary.json", summary)

    # private human-readable report with real names
    lines = ["# SFS dataset — category report (PRIVATE: contains folder names)", "",
             "| Label | Folder | Files | MB | PDF pages | Difficulty | Doc types | Effort |", "|---|---|---|---|---|---|---|---|"]
    for row in table:
        lines.append(f"| {row['label']} | {dmap[row['label']]} | {row['files']} | {row['MB']} | {row['pdf_pages']} | "
                     f"{row['difficulty']} | {', '.join(f'{k}:{v}' for k, v in row['doc_types'].items())} | {row['effort_units']} |")
    lines += ["", "## Per-category purpose (inferred) and recommended extraction", ""]
    for row in table:
        top_types = ", ".join(f"{k} ({v})" for k, v in list(row["doc_types"].items())[:4])
        lines += [f"### {row['label']} — {dmap[row['label']]}", "",
                  f"- Files: {row['files']} ({row['unique_files']} unique), {row['MB']} MB, formats {row['formats']}",
                  f"- Inferred purpose (keyword rules; verify): {top_types}",
                  f"- PDF pages: {row['pdf_pages']} (median {row['pages_per_pdf_median']}/doc); page classes {row['page_classes']}",
                  f"- Languages (doc-level): {row['doc_languages']}",
                  f"- Difficulty: {row['difficulty']} — {'; '.join(row['difficulty_drivers']) or 'clean born-digital text'}",
                  f"- Relationships: {'; '.join(row['relationships']) or 'none detected'}",
                  "- Recommended extraction:"] + [f"  - {m}" for m in row["recommended_methods"]] + [""]
    lines += ["", "## Sub-folders of large categories", ""]
    for sl, name in sorted(sublabels.items()):
        lines.append(f"- {sl}: {name}")
    lines += ["", "## Per-file document type (verify the keyword heuristic here)", "", "| Category | File | Type | Evidence |", "|---|---|---|---|"]
    for r in sorted(inv, key=lambda r: r["rel_path"]):
        lines.append(f"| {r['top_dir_label']} | {r['rel_path']} | {doc_type[r['file_id']]} | {type_source[r['file_id']]} |")
    (priv / "category_report.md").write_text("\n".join(lines), encoding="utf-8")
    write_csv(priv / "category_table.csv", [{**{k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
                                                for k, v in row.items()}, "folder": dmap[row["label"]]} for row in table])
    say(f"category report done in {t.s():.0f} s ({len(table)} categories)")


if __name__ == "__main__":
    main()
