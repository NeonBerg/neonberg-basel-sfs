"""Export layout-based PDF tables and original Excel cells with their coordinates."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from datetime import date, datetime, time, timedelta
from itertools import zip_longest
import json
import logging
from pathlib import Path

from sfs_corpus import open_corpus


def cell_value(value):
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    if hasattr(value, "text") and hasattr(value, "ref"):
        return value.text
    return value


def workbook_records(path, relative):
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    with closing(load_workbook(path, data_only=False, keep_links=False)) as workbook, \
         closing(load_workbook(path, data_only=True, keep_links=False)) as cached:
        for sheet in workbook.worksheets:
            if sheet.sheet_state != "visible":
                continue
            hidden_cols = {column for dimension in sheet.column_dimensions.values() if dimension.hidden
                           for column in range(dimension.min, dimension.max + 1)}
            rows = []
            for row in sheet.iter_rows():
                if not row or sheet.row_dimensions[row[0].row].hidden:
                    continue
                cells = []
                for col, cell in enumerate(row, 1):
                    if cell.value is None or col in hidden_cols:
                        continue
                    is_formula = cell.data_type == "f"
                    value = cached[sheet.title][cell.coordinate].value if is_formula else cell.value
                    details = {"cell": cell.coordinate, "type": cell.data_type,
                               "value": cell_value(value), "number_format": cell.number_format}
                    if is_formula:
                        details["formula"] = cell_value(cell.value)
                        if hasattr(cell.value, "ref"):
                            details["array_range"] = cell.value.ref
                    if cell.comment:
                        details["comment"] = cell.comment.text
                    cells.append(details)
                if cells:
                    rows.append({"row": row[0].row, "cells": cells})
            yield {"path": relative, "locator": f"Sheet {sheet.title!r}", "method": "xlsx_cells",
                   "sheet": sheet.title, "range": sheet.calculate_dimension(), "rows": rows,
                   "merged_ranges": sorted(str(region) for region in sheet.merged_cells.ranges),
                   "columns": [get_column_letter(index) for index in range(1, sheet.max_column + 1)
                               if index not in hidden_cols],
                   "excel_tables": [{"name": table.name, "range": table.ref}
                                    for table in sheet.tables.values()]}


def ruled_grids(page, settings):
    for index, table in enumerate(page.find_tables(settings), 1):
        if len(table.rows) < 2 or len(table.columns) < 2:
            continue
        grid = table.extract(x_tolerance=2, y_tolerance=3)
        if sum(sum(bool(cell and cell.strip()) for cell in row) >= 2 for row in grid) >= 2:
            yield index, table, grid


def pdf_records(path, relative, numbers):
    import pdfplumber

    if not numbers:
        return
    # Read ruled tables. Native PDF evidence still includes the full page text
    # for borderless layouts and tables whose grid cannot be recovered.
    settings = {"snap_tolerance": 3, "join_tolerance": 4, "intersection_tolerance": 5}
    # These installation matrices use shaded rectangles inside merged cells.
    # Treating their edges as rules splits each shared recommendation across rows.
    use_strict = Path(relative).parts[0] == "Hardboard recommendations"
    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    with pdfplumber.open(path, pages=numbers) as pdf:
        for page in pdf.pages:
            try:
                if len(page.horizontal_edges) < 3 or len(page.vertical_edges) < 3:
                    continue
                matches = []
                strategy = "lines"
                if use_strict:
                    strict = {**settings, "horizontal_strategy": "lines_strict",
                              "vertical_strategy": "lines_strict"}
                    matches = list(ruled_grids(page, strict))
                    if matches:
                        strategy = "lines_strict"
                for index, table, grid in matches or ruled_grids(page, settings):
                    x0, top, x1, _ = table.bbox
                    left, upper, right, lower = page.bbox
                    above = (max(left, x0), max(upper, top - 32), min(right, x1), min(lower, top))
                    nearby = None
                    if above[0] < above[2] and above[1] < above[3]:
                        nearby = page.crop(above).extract_text()
                    yield {
                        "path": relative, "locator": f"PDF page {page.page_number}, table {index}",
                        "method": "pdf_ruled_grid", "review_required": True,
                        "grid_strategy": strategy,
                        "page": page.page_number, "bbox_pt": [round(x, 2) for x in table.bbox],
                        "preceding_text": nearby or None, "rows": grid,
                        "cell_boxes_pt": [
                            [None if box is None else [round(x, 2) for x in box] for box in row.cells]
                            for row in table.rows
                        ],
                    }
            except (ValueError, IndexError) as error:
                yield {"path": relative, "locator": f"PDF page {page.page_number}",
                       "method": "pdf_table_error", "error": str(error)}
            finally:
                page.close()


def extract_file(task):
    root, relative, format_name, pages = task
    path = root / relative
    if format_name == "xlsx":
        return list(workbook_records(path, relative))
    return list(pdf_records(path, relative, pages))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    root = args.source.resolve()
    with closing(open_corpus(args.database)) as connection:
        records = connection.execute(
            """SELECT id, path, format FROM documents
               WHERE format IN ('pdf','xlsx') AND status IN ('indexed','partial') ORDER BY path"""
        )
        tasks = []
        for document in records:
            pages = None
            if document["format"] == "pdf":
                pages = [int(row["locator"].rsplit(" ", 1)[1]) for row in connection.execute(
                    """SELECT DISTINCT locator FROM evidence
                       WHERE document_id=? AND kind='pdf_text'""", (document["id"],))]
            tasks.append((root, document["path"], document["format"], pages))
    if args.workers == 1:
        for task in tasks:
            for record in extract_file(task):
                print(json.dumps(record, ensure_ascii=False, allow_nan=False), flush=True)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for records in pool.map(extract_file, tasks):
                for record in records:
                    print(json.dumps(record, ensure_ascii=False, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
