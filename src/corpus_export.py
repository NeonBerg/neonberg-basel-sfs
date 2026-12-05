"""Publish a private, categorized Markdown and JSONL snapshot of the SFS corpus."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata
from urllib.parse import quote

from corpus_codes import normalize_code
from sfs_corpus import open_corpus


CATEGORIES = {
    "(root)": "dataset_terms",
    "Catalogues": "catalogues",
    "DoPs": "declarations_of_performance",
    "EPDs": "environmental_declarations",
    "ETA": "technical_assessments",
    "FM CoC documents": "fm_certificates",
    "FR Images": "images",
    "FR Infos": "technical_updates",
    "Hardboard recommendations": "application_recommendations",
    "International contact sheet": "contacts",
    "Operating instructions": "operating_instructions",
    "Partial safety factors Ym": "design_references",
    "Product Sheets": "product_sheets",
    "Roof Calculator FM calculations": "training_material",
    "Warranties": "warranties",
    "isoweld Pull-through Values": "test_data",
}
STRUCTURED_TABLES = {
    "product_variants": "variants",
    "product_materials": "materials",
    "pull_through_tests": "pull_through_tests",
}


def stable_id(kind, *parts):
    digest = sha256("\0".join(str(part) for part in parts).encode()).hexdigest()[:24]
    return f"{kind}_{digest}"


def clean_text(value):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)


def json_lines(path):
    if path:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    yield json.loads(line)


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def category(document, path):
    if document["format"] in {"jpg", "jpeg", "png"}:
        return "images"
    if document["format"] == "srt" or ".transcript." in path.name.casefold():
        return "training_transcripts"
    if document["collection"] == "FR Infos" and (
        re.fullmatch(r"LA\d{7,}", path.stem, re.I) or "test report" in path.stem.casefold()
    ):
        return "test_reports"
    return CATEGORIES.get(document["collection"], "other")


def date_hint(stem):
    year_first = re.search(r"(?<!\d)(20\d{2})[_. -]?([01]\d)[_. -]?([0-3]\d)(?!\d)", stem)
    day_first = re.search(r"(?<!\d)([0-3]\d)\.([01]\d)\.(20\d{2})(?!\d)", stem)
    for match, reverse in ((year_first, False), (day_first, True)):
        if match:
            fields = [int(field) for field in match.groups()]
            try:
                return date(*(fields[::-1] if reverse else fields)).isoformat()
            except ValueError:
                pass
    return None


def matching_form(name):
    value = unicodedata.normalize("NFKC", name).casefold()
    value = re.sub(r"[‐‑‒–—−]", "-", value).replace("×", "x")
    return re.sub(r"(?<=\d)[,_](?=\d)", ".", value)


def product_matchers(documents, fields):
    names = {row["family"] for kind in ("variants", "materials") for row in fields[kind]}
    for document in documents:
        path = Path(document["path"])
        if document["collection"] == "DoPs" and "_Declaration of Performance" in path.stem:
            names.add(path.stem.split("_Declaration of Performance", 1)[0])
    labels = {}
    for name in sorted(names, key=lambda name: ("," in name, name)):
        labels.setdefault(normalize_code(name), name)
    patterns = {
        code: re.compile(r"(?<![a-z0-9-])" + re.escape(matching_form(name))
                         + r"(?![a-z0-9-]|[.,]\d)")
        for code, name in labels.items()
    }
    return labels, patterns


def metadata(document, path, assigned_category):
    details = {}
    if hint := date_hint(path.stem):
        details["filename_date_hint"] = hint
    if assigned_category == "warranties":
        term = re.fullmatch(r"(\d+) Years", path.parts[1], re.I)
        if term:
            details["warranty_term_years_from_folder"] = int(term.group(1))
    if assigned_category == "fm_certificates":
        match = re.match(r"FM CoC_([^_]+)", path.stem)
        if match:
            details["filename_approval_identifier"] = match.group(1)
    return details


def read_database(connection):
    inventory = [dict(row) for row in connection.execute("SELECT * FROM documents ORDER BY path")]
    evidence = defaultdict(list)
    for row in connection.execute("SELECT * FROM evidence ORDER BY id"):
        evidence[row["document_id"]].append(dict(row))
    issues = defaultdict(list)
    for row in connection.execute("SELECT * FROM extraction_issues ORDER BY rowid"):
        issues[row["document_id"]].append(dict(row))
    fields = {name: [dict(row) for row in connection.execute(f"SELECT * FROM {table}")]
              for table, name in STRUCTURED_TABLES.items()}
    return inventory, evidence, issues, fields


def extractive_summary(records):
    samples = []
    seen = set()
    # Explicit material labels and instructions make better excerpts than running headers.
    preferred = sorted(records, key=lambda row: row["kind"] != "product_material")
    for row in preferred[:12]:
        for line in row["text"].splitlines():
            excerpt = re.sub(r"\s+", " ", line).strip()
            if (36 <= len(excerpt) <= 230 and len(excerpt.split()) >= 5 and excerpt not in seen
                    and not re.search(r"\.{6}|@|https?://|^\W*\d+[./]\d+|All information is|"
                                      r"must be observed|subject to revision|right to make",
                                      excerpt, re.I)):
                samples.append({"text": excerpt, "chunk_id": row["id"], "locator": row["locator"]})
                seen.add(excerpt)
                break
        if len(samples) == 2:
            break
    return samples


def make_chunk(document, row):
    kind, locator, part = row["kind"], row["locator"], row["part"]
    chunk = {
        "id": stable_id("chunk", document["id"], kind, locator, part),
        "document_id": document["id"],
        "category": document["category"],
        "subcategory": document["subcategory"],
        "kind": kind,
        "locator": locator,
        "part": part,
        "text": clean_text(row["text"]),
        "source_path": document["source_path"],
        "language_hint": document["language_hint"],
        "revision_hint": document["revision_hint"],
        "product_ids": document["product_ids"],
        "review_required": kind == "ocr_text",
    }
    if match := re.match(r"PDF page (\d+)", locator):
        chunk["page"] = int(match.group(1))
    return chunk


def markdown_escape(value):
    return re.sub(r"([\\\x60*_\[\]<>])", r"\\\1", str(value))


def markdown_href(target, base):
    return quote(Path(os.path.relpath(target, base)).as_posix(), safe="/.")


def code_block(lines):
    content = "\n\n".join(lines)
    fence = "\x60" * max(3, max((len(x) + 1 for x in re.findall(r"\x60+", content)), default=3))
    return [f"{fence}text", content, fence, ""]


def write_markdown(root, source, doc, documents, chunks, assets, review, tables):
    target = root / doc["markdown_path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    original = markdown_href(source / doc["source_path"], target.parent)
    lines = [f"# {markdown_escape(doc['title'])}", "",
             f"- Category **{doc['category']}**",
             f"- Source [{markdown_escape(doc['source_path'])}]({original})",
             f"- Extraction status **{doc['status']}**"]
    for key, label in (("language_hint", "Language hint"), ("revision_hint", "Revision hint")):
        if doc[key]:
            lines.append(f"- {label} {markdown_escape(doc[key])}")
    for key, value in doc["metadata"].items():
        lines.append(f"- {key.replace('_', ' ').capitalize()} {markdown_escape(value)}")
    if doc["subcategory"]:
        lines.append("- Source folders " + " / ".join(map(markdown_escape, doc["subcategory"])))
    if doc["product_codes"]:
        lines.append("- Related product codes " + ", ".join(map(markdown_escape, doc["product_codes"])))
    if doc["canonical_document_id"]:
        canonical = documents[doc["canonical_document_id"]]
        destination = markdown_href(root / canonical["markdown_path"], target.parent)
        lines.append(f"- Canonical source [{markdown_escape(canonical['title'])}]({destination})")
    if doc["format"] in {"jpg", "jpeg", "png"}:
        lines.extend(["", f"![{markdown_escape(doc['title'])}]({original})"])
    elif assets:
        lines.extend(["", "## Related images", ""])
        for asset in assets:
            link = markdown_href(root / asset["markdown_path"], target.parent)
            lines.append(f"- [{markdown_escape(asset['title'])}]({link})")
    if doc["summary"]:
        lines.extend(["", "## Source excerpts", ""])
        for entry in doc["summary"]:
            lines.append(f"- {markdown_escape(entry['text'])} ({markdown_escape(entry['locator'])})")
    if review:
        lines.extend(["", "## Extraction review", ""])
        for row in review:
            location = f" ({markdown_escape(row['locator'])})" if row.get("locator") else ""
            lines.append(f"- {markdown_escape(row['issue'])}{location}")
    if tables:
        table_path = markdown_href(root / "tables.jsonl", target.parent)
        lines.extend(["", f"[Extracted tables and worksheets]({table_path}) ({len(tables)})."])
    if chunks:
        lines.extend(["", "## Extracted evidence", ""])
        if doc["status"] == "terms_inventory":
            raise ValueError("Dataset terms must stay outside the embedding evidence.")
        groups = defaultdict(list)
        for chunk in chunks:
            groups[chunk["locator"], chunk["kind"]].append(chunk["text"])
        for (locator, kind), parts in groups.items():
            ocr_label = " (OCR, check against source)" if kind == "ocr_text" else ""
            lines.extend([f"### {markdown_escape(locator)}{ocr_label}", "", *code_block(parts)])
    target.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def make_documents(inventory, source, labels, patterns, evidence, fields):
    from PIL import Image

    ids = {row["id"]: stable_id("doc", row["path"]) for row in inventory}
    owner = {row["id"]: row["document_id"] for rows in evidence.values() for row in rows}
    known_products = defaultdict(set)
    for kind in ("variants", "materials"):
        for row in fields[kind]:
            known_products[owner[row["evidence_id"]]].add(normalize_code(row["family"]))
    documents = {}
    for item in inventory:
        internal = item["id"]
        path = Path(item["path"])
        assigned = category(item, path)
        name = matching_form(path.stem)
        matches = {code for code, pattern in patterns.items() if pattern.search(name)}
        codes = sorted(matches | known_products[internal])
        slug = re.sub(r"[^a-z0-9-]+", "-", matching_form(path.stem)).strip("-")[:66]
        key = ids[internal]
        record = {
            "id": key,
            "source_path": item["path"],
            "title": path.stem,
            "category": assigned,
            "subcategory": list(path.parts[1:-1]),
            "source_collection": item["collection"],
            "format": item["format"],
            "sha256": item["sha256"],
            "size_bytes": item["size_bytes"],
            "language_hint": item["language_hint"],
            "revision_hint": item["revision_hint"],
            "status": item["status"],
            "canonical_document_id": ids.get(item["canonical_id"]),
            "markdown_path": f"markdown/{assigned}/{slug or 'source'}-{key[4:]}.md",
            "product_ids": [stable_id("product", code) for code in codes],
            "product_codes": [labels[code] for code in codes],
            "product_match_method": "exact_filename_or_structured_product_sheet" if codes else None,
            "metadata": metadata(item, path, assigned),
        }
        if assigned == "images":
            with Image.open(source / path) as image:
                record["metadata"]["image"] = {"width_px": image.width, "height_px": image.height,
                                                "orientation": image.getexif().get(274, 1)}
        documents[key] = record
    return documents, ids


def supplement_index(rows, by_path):
    for raw in rows:
        item = dict(raw)
        path = item.pop("path")
        document = by_path[path]
        item["id"] = stable_id("observation", document["id"], item["locator"])
        item["document_id"] = document["id"]
        item["source_path"] = path
        item["category"] = document["category"]
        yield item


def make_index(root, manifest):
    content = [
        "# SFS HackApertus pipeline dataset", "",
        "Each Markdown file corresponds to an original source. Use the source links for "
        "verification. JSONL files use UTF-8 and one JSON object per line.", "",
        "- [Dataset manifest](manifest.json)",
        "- [File inventory](documents.jsonl)",
        "- [Evidence for retrieval](chunks.jsonl)",
        "- [Product and image links](products.jsonl)",
        "- [Extracted tables and worksheet cells](tables.jsonl)",
        "- [OCR observations](ocr.jsonl)",
        "- [Extraction review list](review.jsonl)", "",
        "## Categories", "",
    ]
    for key, amount in sorted(manifest["documents_by_category"].items()):
        content.append(f"- [{key.replace('_', ' ').title()}](markdown/{key}/INDEX.md) ({amount})")
    (root / "INDEX.md").write_text("\n".join(content) + "\n", encoding="utf-8")


def save_category_indexes(root, documents):
    grouped = defaultdict(list)
    for doc in documents.values():
        grouped[doc["category"]].append(doc)
    for category_name, entries in grouped.items():
        contents = [f"# {category_name.replace('_', ' ').title()}", "",
                    "[All categories](../../INDEX.md)", ""]
        for entry in entries:
            label = markdown_escape(entry["title"])
            md = quote(Path(entry["markdown_path"]).name)
            contents.append(f"- [{label}]({md}) — {entry['status']}")
        destination = root / "markdown" / category_name / "INDEX.md"
        destination.write_text("\n".join(contents) + "\n", encoding="utf-8")


def export(connection, source, output, ocr_path, tables_path):
    inventory, native, source_issues, fields = read_database(connection)
    labels, patterns = product_matchers(inventory, fields)
    docs, ids = make_documents(inventory, source, labels, patterns, native, fields)
    by_path = {doc["source_path"]: doc for doc in docs.values()}
    ocr = list(supplement_index(json_lines(ocr_path), by_path))
    tables = list(supplement_index(json_lines(tables_path), by_path))
    ocr_by_document = defaultdict(dict)
    for item in ocr:
        locations = ocr_by_document[item["document_id"]]
        if item["locator"] in locations:
            raise ValueError(f"Duplicate OCR location {item['source_path']} {item['locator']}")
        locations[item["locator"]] = item
    tables_by_document = defaultdict(list)
    table_errors = defaultdict(list)
    for item in tables:
        if item["method"] == "pdf_table_error":
            table_errors[item["document_id"]].append(item)
        else:
            tables_by_document[item["document_id"]].append(item)

    chunks, reviews, images = [], [], []
    chunk_by_sql_id = {}
    images_by_product = defaultdict(list)
    products = {stable_id("product", code): {"id": stable_id("product", code), "code": label,
                                            "normalized_code": code, "document_ids": [],
                                            "image_ids": [], "materials": [], "variants": []}
                for code, label in labels.items()}
    for doc in docs.values():
        if doc["category"] == "images":
            images.append({key: doc[key] for key in ("id", "title", "source_path", "metadata",
                                                     "product_ids", "canonical_document_id", "sha256")})
        for product in doc["product_ids"]:
            key = "image_ids" if doc["category"] == "images" else "document_ids"
            products[product][key].append(doc["id"])
            if key == "image_ids" and not doc["canonical_document_id"]:
                images_by_product[product].append(doc)
    for original in inventory:
        original_id = original["id"]
        doc = docs[ids[original_id]]
        records = []
        unreadable = set()
        for row in native[original_id]:
            record = make_chunk(doc, row)
            if not record["text"].strip():
                unreadable.add(row["locator"])
                continue
            chunk_by_sql_id[row["id"]] = record
            records.append(record)
        ocr_records = ocr_by_document[doc["id"]]
        review = [{"locator": locator, "issue": "The native extraction contained no readable characters.",
                   "code": "unreadable_native_text"} for locator in sorted(unreadable - ocr_records.keys())]
        for issue in source_issues[original_id]:
            if issue["locator"] in ocr_records:
                continue
            review.append({"locator": issue["locator"], "issue": issue["issue"]})
        for result in ocr_records.values():
            location = result["locator"]
            if result["lines"] and result["status"] == "text_detected":
                from corpus_extract import chunks as split_chunks

                full_text = "\n".join(item["text"] for item in result["lines"])
                for part, text in enumerate(split_chunks(full_text), 1):
                    records.append(make_chunk(doc, {"kind": "ocr_text", "locator": location,
                                                    "part": part, "text": text}))
            messages = {
                "text_detected": "OCR text recovered. Check numbers, symbols and layout against the original.",
                "no_text_detected": "OCR found no text. The original may be blank or contain artwork.",
                "error": "OCR could not read this source.",
            }
            review.append({"locator": location, "issue": messages[result["status"]],
                           "code": f"ocr_{result['status']}", "observation_id": result["id"]})
        for problem in table_errors[doc["id"]]:
            review.append({"locator": problem["locator"], "issue": "PDF table extraction failed.",
                           "code": "pdf_table_error", "details": problem["error"]})
        doc_tables = tables_by_document[doc["id"]]
        doc["summary"] = extractive_summary(records)
        doc["chunk_count"] = len(records)
        doc["table_count"] = len(doc_tables)
        doc["review_count"] = len(review)
        doc["ocr_counts"] = dict(Counter(result["status"] for result in ocr_records.values()))
        if not native[original_id] and records and doc["status"] == "no_usable_text":
            doc["status"] = "ocr_only"
        related = {asset["id"]: asset for product in doc["product_ids"]
                   for asset in images_by_product[product]}
        doc["related_image_ids"] = list(related) if doc["category"] != "images" else []
        write_markdown(output, source, doc, docs, records, list(related.values()), review, doc_tables)
        chunks.extend(records)
        reviews.extend({"document_id": doc["id"], "source_path": doc["source_path"], **issue}
                       for issue in review)
    for field, rows in fields.items():
        for row in rows:
            record = chunk_by_sql_id[row.pop("evidence_id")]
            row.update({"chunk_id": record["id"], "document_id": record["document_id"],
                        "source_path": record["source_path"], "locator": record["locator"]})
            if field != "pull_through_tests":
                product = stable_id("product", normalize_code(row["family"]))
                row["product_id"] = product
                products[product][field].append(row)
        write_jsonl(output / f"{field}.jsonl", rows)
    write_jsonl(output / "documents.jsonl", docs.values())
    write_jsonl(output / "chunks.jsonl", chunks)
    write_jsonl(output / "products.jsonl", products.values())
    write_jsonl(output / "images.jsonl", images)
    write_jsonl(output / "tables.jsonl", (row for row in tables if row["method"] != "pdf_table_error"))
    write_jsonl(output / "ocr.jsonl", ocr)
    write_jsonl(output / "review.jsonl", reviews)
    manifest = {
        "schema_version": 1,
        "documents": len(docs), "chunks": len(chunks), "products": len(products),
        "images": len(images), "linked_images": sum(bool(asset["product_ids"]) for asset in images),
        "documents_by_category": dict(Counter(doc["category"] for doc in docs.values())),
        "documents_by_status": dict(Counter(doc["status"] for doc in docs.values())),
        "chunks_by_kind": dict(Counter(row["kind"] for row in chunks)),
        "tables_by_method": dict(Counter(row["method"] for row in tables)),
        "ocr_pdf_pages": dict(Counter(row["status"] for row in ocr if row["locator"].startswith("PDF page"))),
        "ocr_images": dict(Counter(row["status"] for row in ocr if row["locator"] == "Image")),
        "typed_rows": {key: len(rows) for key, rows in fields.items()},
        "review_records": len(reviews),
    }
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
    save_category_indexes(output, docs)
    make_index(output, manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ocr", type=Path)
    parser.add_argument("--tables", type=Path)
    args = parser.parse_args()
    root, destination = args.source.resolve(), args.out.resolve()
    repo = Path(__file__).resolve().parents[1]
    if destination.is_relative_to(root) or destination.is_relative_to(repo):
        parser.error("Keep the exported corpus outside the original source and public repository.")
    if destination.exists():
        parser.error("Choose a new --out directory for this snapshot.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".sfs-export-", dir=destination.parent) as temporary:
        staging = Path(temporary)
        with closing(open_corpus(args.database)) as connection:
            manifest = export(connection, root, staging, args.ocr, args.tables)
        staging.rename(destination)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
