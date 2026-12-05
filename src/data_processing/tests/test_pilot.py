"""Synthetic end-to-end tests for the PDF engine, chunk contract and verification gates.

Run:  python -I src/data_processing/tests/test_pilot.py
"""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from data_processing.common.contract import (NITISH_KEYS, find_doc_version, find_products,  # noqa: E402
                                             normalize_product_code, parse_date)
from data_processing.common.io import assemble_shard, read_jsonl, write_doc_cache, write_jsonl  # noqa: E402
from data_processing.pdf_engine.engine import EngineConfig, extract_document  # noqa: E402
from data_processing.tests.synthetic_pdf import build, build_merged  # noqa: E402
from data_processing.verify.checks import verify_shard  # noqa: E402


class PilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="nb_test_"))
        cls.dataset = cls.tmp / "dataset"
        pdf = build(cls.dataset / "Synthetic" / "XF-100_EN.pdf")
        sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
        cls.res = extract_document(str(pdf), sha256=sha, file_paths=["Synthetic/XF-100_EN.pdf"], category="DTEST",
                                   owner_shard="pdf_core", cfg=EngineConfig())
        cls.shard = cls.tmp / "kb" / "shards" / "pdf_core"
        write_doc_cache(cls.shard, cls.res["manifest"][0]["doc_id"], cls.res)
        assemble_shard(cls.shard)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---------------- contract
    def test_nitish_keys_first_and_typed(self):
        self.assertTrue(self.res["chunks"])
        for c in self.res["chunks"]:
            self.assertEqual(list(c)[:11], NITISH_KEYS)
            self.assertIsInstance(c["page"], int)
            self.assertIsInstance(c["products"], list)

    def test_doc_metadata(self):
        d = self.res["manifest"][0]
        self.assertEqual(d["doc_title"], "Synthetic Product Sheet XF-100")
        self.assertEqual(d["doc_title_source"], "first_page_largest_text")
        self.assertEqual(d["date"], "2024-03-01")
        self.assertEqual(d["date_raw"], "01.03.2024")
        self.assertEqual(d["version"], "Version V3.01")
        self.assertEqual(d["doc_type"], "product_sheet")
        self.assertEqual(d["pages"], 5)
        self.assertEqual(d["verification_status"], "unverified")     # failed + partial pages present

    # ---------------- pages / failures
    def test_page_records_and_failures(self):
        st = {p["page"]: p["status"] for p in self.res["pages"]}
        self.assertEqual(st, {1: "ok", 2: "ok", 3: "partial", 4: "failed", 5: "blank"})
        codes = {(i["page"], i["code"], i["fallback"]) for i in self.res["issues"]}
        self.assertIn((3, "PAGE_TEXT_SPARSE", "ocr"), codes)
        self.assertIn((4, "PAGE_NO_TEXT_LAYER", "ocr"), codes)
        self.assertFalse([c for c in self.res["chunks"] if c["page"] in (4, 5)])
        self.assertIn("[Page 4: no usable text layer", self.res["markdown"])

    def test_printed_pages_are_candidates_only(self):
        pp = {p["page"]: (p["printed_page"], p["printed_page_status"]) for p in self.res["pages"]}
        self.assertEqual(pp[1], ("1", "candidate"))
        self.assertEqual(pp[2], ("2", "candidate"))
        self.assertIsNone(pp[4][0])

    # ---------------- tables
    def test_table_rows_headers_and_conditions(self):
        self.assertEqual(len(self.res["tables"]), 1)
        t = self.res["tables"][0]
        self.assertEqual(t["rows"][0], ["Art.-Nr.", "Length [mm]", "Material"])
        self.assertEqual(t["rows"][2], ["9900124", "32", "A4"])
        self.assertEqual(t["header_rows"], 1)
        self.assertEqual(t["caption"], "Technical data XF-100")
        self.assertTrue(t["footnotes"] and t["footnotes"][0].startswith("1)"))
        self.assertEqual(t["verification_status"], "verified")
        self.assertEqual(t["verification"]["cells_agree"], t["verification"]["cells_compared_with_pdfium"])
        tc = [c for c in self.res["chunks"] if c["content_type"] == "table"]
        self.assertEqual(len(tc), 1)
        self.assertIn("| Art.-Nr. | Length [mm] | Material |", tc[0]["text"])
        self.assertIn("1) for steel substructure", tc[0]["text"])          # condition kept with the rows
        self.assertIn("**Technical data XF-100**", tc[0]["text"])
        self.assertEqual(tc[0]["products"], ["9900123", "9900124"])          # identifier column

    # ---------------- chunking
    def test_chunks_page_bounded_with_overlap(self):
        p2 = [c for c in self.res["chunks"] if c["page"] == 2]
        self.assertGreaterEqual(len(p2), 2)
        self.assertTrue(all(c["chunk_id"].startswith(c["doc_id"] + ":p0002:") for c in p2))
        self.assertGreater(p2[1]["overlap_tokens"], 0)
        self.assertLessEqual(max(c["tokens"] for c in p2), 768)
        self.assertEqual(p2[0]["section"], "Installation")

    def test_text_products_and_coverage(self):
        p1 = [c for c in self.res["chunks"] if c["page"] == 1 and c["content_type"] == "text"]
        self.assertIn("9900123", p1[0]["products"])                           # labelled article number
        self.assertTrue(all(p["text_coverage"] >= 0.995 for p in self.res["pages"] if p["status"] == "ok"))

    def test_merged_header_paths_units_and_reference_rows(self):
        pdf = build_merged(self.tmp / "dataset" / "Synthetic" / "ZZ-7_EN.pdf")
        r = extract_document(str(pdf), sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
                             file_paths=["Synthetic/ZZ-7_EN.pdf"], category="DTEST", owner_shard="pdf_core")
        self.assertEqual(len(r["tables"]), 2)
        t = r["tables"][0]
        self.assertEqual(t["header_rows"], 2)
        self.assertEqual(t["header_source"], "grid_rows")
        e = r["tables"][1]                                                   # headings printed above the grid
        self.assertEqual(e["header_source"], "above_table_text")
        self.assertEqual(e["external_header"], ["Art.-Nr.", "d [mm]", "L [mm]"])
        self.assertEqual(e["data_start_row"], 0)
        self.assertEqual([c["unit"] for c in e["columns"]], [None, "mm", "mm"])
        self.assertEqual(e["table_role"], "defining")
        ec = [c for c in r["chunks"] if e["table_id"] in c["table_ids"]][0]
        self.assertIn("| Art.-Nr. | d [mm] | L [mm] |", ec["text"])
        self.assertIn("| 9900301 | 4,8 | 25 |", ec["text"])
        self.assertEqual(ec["products"], ["9900300", "9900301"])
        p2 = [c for c in r["chunks"] if c["page"] == 2 and c["content_type"] == "text"]
        self.assertFalse(any("d [mm]" in c["text"] for c in p2))            # heading words not duplicated as text
        self.assertEqual([c["header_path"] for c in t["columns"]],
                         [["Art.-Nr."], ["Dimensions [mm]", "d"], ["Dimensions [mm]", "L"]])
        self.assertEqual([c["unit"] for c in t["columns"]], [None, "mm", "mm"])
        self.assertTrue(t["merged_cells"])                                   # relationships recorded, not lost
        self.assertIsNone(t["rows"][0][2])                                   # raw stays raw
        self.assertEqual(t["rows_expanded"][0][2], "Dimensions [mm]")       # expansion is separate (derived)
        self.assertEqual(t["table_role"], "reference")
        self.assertEqual(t["row_roles"], ["reference", "reference"])
        tc = [c for c in r["chunks"] if c["content_type"] == "table"][0]
        self.assertEqual(tc["row_role"], "reference")
        self.assertIn("| 9900201 | 6,3 | 32 |", tc["text"])                 # original values and decimal comma kept
        self.assertEqual(self.res["tables"][0]["table_role"], "defining")    # the XF-100 spec table

    def test_product_code_normalization(self):
        self.assertEqual(normalize_product_code("QX-6,1"), "QX-6.1")
        self.assertEqual(normalize_product_code("qx 6.1"), "QX-6.1")
        self.assertEqual(normalize_product_code("QX–6,1"), "QX-6.1")
        self.assertNotEqual(normalize_product_code("QX-6,1"), normalize_product_code("QX-6,10"))
        self.assertEqual(normalize_product_code("XF-100-5,5 x 25"), "XF-100-5.5X25")
        self.assertNotEqual(normalize_product_code("XF-100-5,5x25"), normalize_product_code("XF-100-5,5x32"))
        self.assertEqual(find_doc_version([], "product_sheet_EXAMPLE_EN_V3.01.pdf"),
                         {"version": "V3.01", "version_source": "file_name"})
        self.assertEqual(find_doc_version([], "plain_name.pdf")["version"], None)

    def test_helpers(self):
        self.assertEqual(parse_date("03/04/2025", "EN")[1], "ambiguous")
        self.assertEqual(parse_date("Stand 03/2024")[0], "2024-03")
        prods, cands = find_products("EN 14592 and DIN 7504 apply; see XF-100.")
        self.assertEqual(prods, [])
        self.assertIn("XF-100", cands)
        self.assertNotIn("EN-14592", cands)

    # ---------------- v0.2 corrections
    def test_strict_cell_comparison(self):
        from data_processing.pdf_engine.engine import _strict
        self.assertEqual(_strict("4,8 – 5"), _strict("4,8-5"))           # dash glyph variants are the same symbol
        self.assertEqual(_strict("Befes-\ntigung"), _strict("Befes\x02tigung"))   # pdfium line-break hyphen marker
        self.assertNotEqual(_strict("4,8"), _strict("4.8"))             # decimal separator kept
        self.assertNotEqual(_strict("-5"), _strict("5"))                 # sign kept
        self.assertNotEqual(_strict("1234567"), _strict("1243567"))     # character order kept

    def _big_table(self, n_cols, cell, foot=()):
        from data_processing.pdf_engine.engine import _table_markdown
        rows = [[f"H{c} [mm]" for c in range(n_cols)], [f"99001{c:02d}" if c == 0 else cell for c in range(n_cols)],
                ["9900200"] + ["7"] * (n_cols - 1)]
        full, header_md, body, ft, hr, ds, src = _table_markdown({"rows": rows}, {"text": "Spec table"},
                                                                 [{"text": f} for f in foot])
        cols = [{"col": c, "header_path": [rows[0][c]]} for c in range(n_cols)]
        return {"full": full, "header_md": header_md, "body": body, "foot": ft, "caption": "Spec table",
                "columns": cols, "data_rows": rows[1:], "id_values": [[rows[1][0]], ["9900200"]]}

    def test_oversized_row_split_into_records_without_loss(self):
        from data_processing.common.contract import TokenCounter
        from data_processing.pdf_engine.engine import _table_chunks
        tok = TokenCounter()
        el = self._big_table(6, "lorem ipsum dolor sit amet. " * 150, foot=["1) valid for steel"])
        parts = _table_chunks(el, tok, 768)
        self.assertTrue(all(tok(p["text"]) <= 768 for p in parts))
        rec = [p for p in parts if p["table_format"] == "record"]
        self.assertTrue(rec and all("Table row 1 — 9900100" in p["text"] for p in rec))   # subject kept in every part
        self.assertTrue(all("1) valid for steel" in p["text"] for p in parts))           # condition kept
        joined = " ".join(p["text"] for p in rec)
        self.assertEqual(joined.count("lorem"), 150 * 5)                                     # nothing truncated
        self.assertIn("H3 [mm]", joined)                                                     # header + unit kept
        self.assertTrue(any(p["table_format"] == "rows" and "| 9900200 |" in p["text"] for p in parts))

    def test_oversized_header_and_footnotes(self):
        from data_processing.common.contract import TokenCounter
        from data_processing.pdf_engine.engine import _table_chunks
        tok = TokenCounter()
        el = self._big_table(3, "12", foot=["2) " + "condition text " * 400])
        parts = _table_chunks(el, tok, 768)
        self.assertTrue(all(tok(p["text"]) <= 768 for p in parts))
        self.assertEqual(" ".join(p["text"] for p in parts if p["table_format"] == "conditions").count("condition text"), 400)

    # ---------------- verification gates
    def test_verify_clean(self):
        rep = verify_shard(self.shard, self.dataset, check_hash=True)
        self.assertTrue(rep["ok"], rep["error_counts"])

    def _mutated(self, fn):
        d = self.tmp / "mut"
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(self.shard, d)
        fn(d)
        return verify_shard(d, self.dataset)

    def _edit(self, d, kind, f):
        recs = read_jsonl(d / f"{kind}.jsonl")
        write_jsonl(d / f"{kind}.jsonl", f(copy.deepcopy(recs)))

    def test_verify_catches_missing_key(self):
        rep = self._mutated(lambda d: self._edit(d, "chunks", lambda r: [{k: v for k, v in c.items() if k != "section"} for c in r]))
        self.assertIn("NITISH_KEY_MISSING", rep["error_counts"])

    def test_verify_catches_duplicate_and_wrong_page(self):
        def f(r):
            r.append(dict(r[0]))
            r[1]["page"] = 99
            return r
        rep = self._mutated(lambda d: self._edit(d, "chunks", f))
        self.assertIn("DUPLICATE_CHUNK_ID", rep["error_counts"])
        self.assertIn("CHUNK_PAGE_OUT_OF_RANGE", rep["error_counts"])

    def test_verify_catches_missing_page_record_and_swapped_values(self):
        def drop_page(d):
            self._edit(d, "pages", lambda r: [p for p in r if p["page"] != 2])

        rep = self._mutated(drop_page)
        self.assertIn("PAGE_RECORDS_MISSING", rep["error_counts"])

        def swap(d):                                                      # swapped row values no longer match the markdown
            def f(r):
                for c in r:
                    if c["content_type"] == "table":
                        c["text"] = c["text"].replace("| 9900123 | 25 |", "| 9900123 | 32 |")
                return r
            self._edit(d, "chunks", f)
        rep = self._mutated(swap)
        self.assertIn("TABLE_CHUNK_NOT_IN_MARKDOWN", rep["error_counts"])

    def test_verify_catches_unbacked_verified_table(self):
        def f(r):
            r[0]["verification"]["cells_agree"] = 0
            return r
        rep = self._mutated(lambda d: self._edit(d, "tables", f))
        self.assertIn("TABLE_VERIFIED_WITHOUT_EVIDENCE", rep["error_counts"])


class ValidatedFactTests(unittest.TestCase):
    """Manual-validation import: decisions, source checks, token limit, overlay (synthetic records only)."""

    def test_import_validated_facts(self):
        from data_processing.import_validated_facts import build
        man = {"d_synth": {"doc_id": "d_synth", "doc_title": "Synthetic sheet", "doc_type": "product_sheet", "pages": 2,
                           "file_path": "synthetic/sheet.pdf", "file_paths": ["synthetic/sheet.pdf"]}}
        pages = {("d_synth", 1): {"language": "de"}}
        chunks = {"d_synth:p0001:c001": {"chunk_id": "d_synth:p0001:c001"}}
        tables = {"t_synth": {"table_id": "t_synth"}}
        big = "| A | B |\n|---|---|\n" + "\n".join(f"| QX-{i} | {i},5 mm |" for i in range(400))
        items = [
            {"id": "A1", "kind": "line", "doc_id": "d_synth", "page": 1, "decision": "approve", "text": "Length  4,8 mm",
             "chunk_id": "d_synth:p0001:c001", "ocr": False},
            {"id": "B2", "kind": "mark", "doc_id": "d_synth", "page": 1, "decision": "correct", "row_label": "QX-6,1",
             "column_label": "Steel", "meaning": "suitable", "table_id": "t_synth", "r": 3, "c": 2, "bbox": [1, 2, 3, 4]},
            {"id": "B3", "kind": "mark", "doc_id": "d_synth", "page": 1, "decision": "approve", "row_label": "", "column_label": "x"},
            {"id": "C4", "kind": "table", "doc_id": "d_synth", "page": 1, "decision": "correct", "table_id": "t_synth", "text": big},
            {"id": "M1", "kind": "added", "doc_id": "d_synth", "page": 9, "decision": "approve", "text": "out of range"},
            {"id": "A5", "kind": "line", "doc_id": "d_synth", "page": 1, "decision": "reject", "text": "x"},
        ]
        ch, ov, st = build(items, man, pages, chunks, tables, "2026-12-04T00:00:00Z")
        self.assertEqual(st["accepted_line"], 1)
        self.assertEqual(st["accepted_mark"], 1)
        self.assertEqual(st["rejected_mark_without_labels"], 1)
        self.assertEqual(st["rejected_unknown_source"], 1)
        self.assertEqual(st["skipped_reject"], 1)
        self.assertEqual(ch[0]["text"], "Length 4,8 mm")
        self.assertTrue(all(list(c)[:11] == NITISH_KEYS for c in ch))
        self.assertTrue(all(c["verification_status"] == "verified" and c["content_type"] == "validated_fact" for c in ch))
        self.assertTrue(all(c["tokens"] <= 768 for c in ch))
        mark = next(c for c in ch if c["verification"]["source_method"] == "pixel_ink_mark")
        self.assertEqual(mark["provenance"], "derived")
        self.assertIn("QX-6,1 - Steel: suitable", mark["text"])
        groups = [c for c in ch if c["verification"]["source_method"] == "manual_table_correction"]
        self.assertGreater(len(groups), 1)
        self.assertTrue(all(g["text"].startswith("| A | B |") for g in groups))      # header repeated per group
        rows = sum(len(g["text"].splitlines()) - 2 for g in groups)
        self.assertEqual(rows, 400)                                                   # no row lost
        self.assertEqual({(o["target_type"], o["status"]) for o in ov},
                         {("chunk", "verified_manual"), ("table", "superseded_by_manual_correction")})
        sup = next(o for o in ov if o["target_type"] == "table")
        self.assertEqual(sup["replacement_chunk_ids"], [g["chunk_id"] for g in groups])   # correction never promotes original
        self.assertFalse(any(o["status"] == "verified_manual" and o["target_type"] == "table" for o in ov))
        self.assertEqual(len({c["chunk_id"] for c in ch}), len(ch))


if __name__ == "__main__":
    unittest.main(verbosity=2)
