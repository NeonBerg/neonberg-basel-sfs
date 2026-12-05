"""Metadata for standalone image files (no pixels published) + evidence-supported product associations.

An association is recorded only when a token of the file name or folder path normalizes to a product key that
also occurs in the extracted documents (evidence: file_name/folder token + the documents where the key occurs).
"""
from __future__ import annotations

import re
from pathlib import Path

from data_processing.common.contract import SCHEMA_VERSION, find_products, normalize_product_code, product_key


def image_record(path: Path, rel_paths: list[str], sha256: str, category: str, product_index: dict) -> dict:
    from PIL import Image
    rec = {"schema_version": SCHEMA_VERSION, "record_type": "image", "image_id": "i_" + sha256[:16], "origin": "standalone_file",
           "doc_id": None, "page": None, "bbox": None, "object_index": None, "file_path": sorted(rel_paths)[0],
           "file_paths": sorted(rel_paths), "sha256": sha256, "category": category, "bytes": path.stat().st_size,
           "width": None, "height": None, "mode": None, "format": None, "exif_datetime": None, "asset_path": None,
           "product_associations": [], "provenance": "extracted", "verification_status": "verified", "warnings": []}
    try:
        with Image.open(path) as im:
            rec.update(width=im.width, height=im.height, mode=im.mode, format=im.format)
            dt = (im.getexif() or {}).get(306)
            rec["exif_datetime"] = str(dt) if dt else None
    except Exception as e:
        rec["verification_status"] = "failed"
        rec["warnings"].append(f"IMAGE_OPEN_FAILED:{type(e).__name__}")
    seen = set()
    for rp in rec["file_paths"]:
        parts = Path(rp).parts
        for where, text in [("file_name", Path(rp).stem)] + [("folder", p) for p in parts[:-1]]:
            text = re.sub(r"[_]+", " ", text)
            strict, cands = find_products(text)
            toks = set(strict) | set(cands) | set(re.findall(r"\b\d{7,8}\b", text))
            for t in toks:
                key = product_key(t)
                if key in product_index and key not in seen:
                    seen.add(key)
                    rec["product_associations"].append({
                        "product_key": key, "product_code": normalize_product_code(t), "evidence": f"{where}_token",
                        "evidence_doc_ids": sorted(product_index[key])[:20], "provenance": "inferred"})
    return rec
