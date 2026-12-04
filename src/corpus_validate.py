"""Check a pipeline export against its source inventory and internal references."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from urllib.parse import unquote

from corpus_export import json_lines
from sfs_corpus import sources


def require(condition, message):
    if not condition:
        raise ValueError(message)


def indexed_records(root, kind):
    result = {}
    for row in json_lines(root / f"{kind}.jsonl"):
        key = row["id"]
        require(key not in result, f"Duplicate {kind} ID {key}")
        result[key] = row
    return result


def check_markdown(root):
    links = 0
    for path in root.rglob("*.md"):
        fence = None
        for line in path.read_text(encoding="utf-8").splitlines():
            match = re.match(r"^(\x60{3,})", line)
            if match:
                length = len(match.group())
                if fence is None:
                    fence = length
                elif line.strip() == match.group() and length >= fence:
                    fence = None
                continue
            if fence is not None:
                continue
            for link in re.findall(r"\]\(([^)\s]+)\)", line):
                require((path.parent / unquote(link)).is_file(), f"Broken Markdown link in {path}: {link}")
                links += 1
        require(fence is None, f"Unclosed Markdown block in {path}")
    return links


def validate(root, source):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    require(manifest["schema_version"] == 1, "Unsupported export schema")
    docs = indexed_records(root, "documents")
    chunks = indexed_records(root, "chunks")
    products = indexed_records(root, "products")
    assets = indexed_records(root, "images")
    tables = indexed_records(root, "tables")
    ocr = indexed_records(root, "ocr")
    reviews = list(json_lines(root / "review.jsonl"))
    src_paths = {path.relative_to(source).as_posix() for path in sources(source)}
    exported_paths = {doc["source_path"] for doc in docs.values()}
    require(len(docs) == len(exported_paths) and src_paths == exported_paths,
            "Exported file inventory differs from the source directory")
    require(Counter(doc["category"] for doc in docs.values()) == manifest["documents_by_category"],
            "Category totals differ from the manifest")
    require(Counter(row["method"] for row in tables.values()) ==
            {key: count for key, count in manifest["tables_by_method"].items() if key != "pdf_table_error"},
            "Table totals differ from the manifest")
    for kind, count in (("documents", len(docs)), ("chunks", len(chunks)),
                        ("products", len(products)), ("images", len(assets)),
                        ("review_records", len(reviews))):
        require(count == manifest[kind], f"{kind} total differs from the manifest")

    counts = Counter(chunk["document_id"] for chunk in chunks.values())
    for doc in docs.values():
        key = doc["id"]
        require((source / doc["source_path"]).stat().st_size == doc["size_bytes"],
                f"Source size changed for {key}")
        require((root / doc["markdown_path"]).is_file(), f"Missing Markdown for {key}")
        require(doc["chunk_count"] == counts[key], f"Chunk count differs for {key}")
        require(set(doc["product_ids"]) <= products.keys(), f"Unknown product in {key}")
        require(set(doc["related_image_ids"]) <= assets.keys(), f"Unknown related image in {key}")
        if target := doc["canonical_document_id"]:
            require(target in docs and target != key and counts[key] == 0,
                    f"Invalid canonical link {key}")
        for excerpt in doc["summary"]:
            require(excerpt["chunk_id"] in chunks and chunks[excerpt["chunk_id"]]["document_id"] == key,
                    f"Unknown summary evidence in {key}")
    for row in [*chunks.values(), *tables.values(), *ocr.values(), *reviews]:
        key = row["document_id"]
        require(key in docs and row["source_path"] == docs[key]["source_path"],
                f"Invalid document reference for {row.get('id', key)}")
    for chunk in chunks.values():
        doc = docs[chunk["document_id"]]
        require(chunk["category"] == doc["category"] and bool(chunk["text"].strip()),
                f"Invalid chunk {chunk['id']}")
        if chunk["kind"] == "ocr_text":
            require(chunk["review_required"], f"OCR chunk lacks a review flag {chunk['id']}")
    for table in tables.values():
        if table["method"] == "pdf_ruled_grid":
            require(table["review_required"] and len(table["rows"]) == len(table["cell_boxes_pt"]),
                    f"Invalid PDF grid {table['id']}")
    for asset in assets.values():
        require(asset["id"] in docs and docs[asset["id"]]["category"] == "images",
                f"Invalid image reference {asset['id']}")
    for product in products.values():
        require(set(product["document_ids"]) <= docs.keys() and set(product["image_ids"]) <= assets.keys(),
                f"Invalid product relationships {product['id']}")
    for kind, expected in manifest["typed_rows"].items():
        rows = list(json_lines(root / f"{kind}.jsonl"))
        require(len(rows) == expected, f"Invalid typed row count for {kind}")
        for row in rows:
            key = row["chunk_id"]
            require(key in chunks and row["document_id"] == chunks[key]["document_id"]
                    and row["locator"] == chunks[key]["locator"], f"Invalid typed evidence {key}")
            if kind != "pull_through_tests":
                require(row["product_id"] in products, f"Unknown product for {key}")
    return {"status": "passed", "documents": len(docs), "chunks": len(chunks),
            "products": len(products), "images": len(assets), "tables_and_worksheets": len(tables),
            "ocr_observations": len(ocr), "markdown_links_checked": check_markdown(root)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(validate(args.export.resolve(), args.source.resolve()), indent=2))


if __name__ == "__main__":
    main()
