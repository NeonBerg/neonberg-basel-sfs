"""Extract citable passages and typed rows from the local SFS source files."""

from dataclasses import dataclass
from itertools import groupby
import re

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
import pdfplumber
import pypdfium2
from corpus_codes import normalize_code


@dataclass
class Passage:
    kind: str
    locator: str
    text: str
    part: int = 1
    variant: tuple | None = None
    material: tuple | None = None
    pull_through: tuple | None = None


@dataclass
class Issue:
    locator: str
    message: str


def chunks(text, limit=1500, overlap=180):
    text = text.strip()
    while len(text) > limit:
        end = max(text.rfind("\n", limit * 2 // 3, limit),
                  text.rfind(" ", limit * 2 // 3, limit))
        end = end if end >= 0 else limit
        yield text[:end].strip()
        start = text.find(" ", end - overlap, end)
        text = text[start + 1 if start >= 0 else end:].lstrip()
    if text:
        yield text


def passages(kind, locator, content):
    for part, text in enumerate(chunks(content), 1):
        yield Passage(kind, locator, text, part)


def product_range(page, family, locator):
    """Read the standard English product-sheet table by its column positions."""
    rows = page.extract_text_lines(layout=False, return_chars=False)
    for row in rows:
        row["words"] = page.crop((0, row["top"] - 0.1, page.width,
                                  row["bottom"] + 0.1)).extract_words()
    header_index = next(
        (i for i, line in enumerate(rows)
         if re.search(r"\bProduct code\b.*\bMaterial no\.", line["text"], re.I)),
        None,
    )
    if header_index is None:
        return

    headers = {w["text"].casefold(): w for w in rows[header_index]["words"]}
    pack_header = headers.get("pu")
    length_header = headers.get("l")
    length_x = None
    if length_header:
        # The table right-aligns values with the small "mm" label after L.
        units = [w["x1"] for w in rows[header_index]["words"]
                 if w["text"] == "mm" and 0 <= w["x0"] - length_header["x1"] < 7]
        length_x = units[0] if units else length_header["x1"]
    code_x = rows[header_index]["words"][0]["x0"]
    pack = None
    prior_top = rows[header_index]["top"]
    in_data = False
    pack_rules = []
    if pack_header:
        pack_x = (pack_header["x0"] + pack_header["x1"]) / 2
        pack_rules = [line["top"] for line in page.horizontal_edges
                      if line["x0"] <= pack_x <= line["x1"]]
    for row in rows[header_index + 1:]:
        words = row["words"]
        if not words:
            continue
        if not in_data and set(row["text"].casefold().split()) == {"mm"}:
            continue
        material = words[-1]
        if (abs(words[0]["x0"] - code_x) > 5 or
                material["x0"] < headers["material"]["x0"] - 5 or
                not re.fullmatch(r"\d{6,9}", material["text"])):
            break
        code_words = [words[0]]
        # Variant codes in the private-label sheets can have a brand prefix.
        if code_words[0]["text"].casefold() in {"sarnafast", "sarnabar"}:
            prefix_end = next((i for i, w in enumerate(words[1:], 1)
                               if re.search(r"\d", w["text"])), None)
            if prefix_end is None or prefix_end >= len(words) - 1:
                break
            code_words = words[:prefix_end + 1]
        code = " ".join(w["text"] for w in code_words)
        if not re.search(r"\d", code):
            break
        in_data = True
        size = None
        if length_x is not None:
            lengths = [w["text"] for w in words[len(code_words):-1]
                       if abs(w["x1"] - length_x) < 5
                       and re.fullmatch(r"\d+(?:[.,]\d+)?", w["text"])]
            if len(lengths) == 1:
                size = float(lengths[0].replace(",", "."))
        if any(prior_top < rule < row["top"] for rule in pack_rules):
            pack = None
        if pack_header:
            quantities = [w["text"] for w in words[len(code_words):-1]
                          if abs(w["x1"] - pack_header["x1"]) < 5
                          and w["text"].isdigit()]
            if len(quantities) == 1:
                pack = int(quantities[0])
        prior_top = row["top"]
        value = material["text"]
        fields = [f"Product range for {family}", f"Product code: {code}",
                  f"Material number: {value}"]
        if size is not None:
            fields.append(f"Length: {size:g} mm")
        if pack is not None:
            fields.append(f"Pack quantity: {pack} pieces")
        yield Passage("product_variant", f"{locator}, Product Range, {code} ({value})",
                      " | ".join(fields),
                      variant=(family, normalize_code(family), code, normalize_code(code),
                               value, size, pack))


def pdf_passages(path, collection):
    table_pages = []
    family = (path.name.split("_Product Sheet_", 1)[0]
              if collection == "Product Sheets" and "_Product Sheet_" in path.name else None)
    with pypdfium2.PdfDocument(path) as pdf:
        for number, page in enumerate(pdf, 1):
            locator = f"PDF page {number}"
            try:
                textpage = page.get_textpage()
                try:
                    page_text = textpage.get_text_bounded().replace("\r\n", "\n")
                finally:
                    textpage.close()
            finally:
                page.close()
            if page_text.strip():
                yield from passages("pdf_text", locator, page_text)
                if family:
                    if "Product Range" in page_text or "Material no." in page_text:
                        table_pages.append(number)
                    if number == 1:
                        yield from material_passages(page_text, family, locator)
            else:
                yield Issue(locator, "No text layer detected. Review for OCR or artwork.")
    if table_pages:
        with pdfplumber.open(path, pages=table_pages) as pdf:
            for page in pdf.pages:
                locator = f"PDF page {page.page_number}"
                yield from product_range(page, family, locator)


def material_passages(text, family, locator):
    labels = dict.fromkeys(re.findall(r"(?im)^[ \t]*Material:[ \t]*([^\n]+)", text))
    for part, label in enumerate(labels, 1):
        value = label.strip()
        base = re.search(r"\b(austenitic stainless steel|stainless steel|carbon steel|"
                         r"polyamide|polypropylene)\b", value, re.I)
        grade = re.search(r"\b(?:grade\s+)?(A[24]|PA\s?6(?:\.6)?|PP)\b", value, re.I)
        if base:
            group = base.group(1).lower().removeprefix("austenitic ")
            yield Passage("product_material", f"{locator}, Material",
                          f"Product: {family} | Material: {value}", part,
                          material=(family, group, grade.group(1).upper() if grade else None, value))


PULL_THROUGH_FIELDS = (
    "Membrane type", "Product", "Manufacturer", "Thickness (mm)", "Lab order",
    "Mean tensile test at 23 °C (N)", "Tensile standard deviation (N)", "k value",
    "Tensile F5% (N)", "Characteristic value (N)", "Safety factor",
    "Calculated pull-through design value (N)", "Limited pull-through design value (N)",
    "Comments",
)


def excel_passages(path):
    workbook = load_workbook(path, data_only=True)
    try:
        for sheet in workbook.worksheets:
            if sheet.sheet_state != "visible":
                yield Issue(f"Sheet {sheet.title!r}", "Hidden worksheet omitted.")
                continue
            hidden_columns = {get_column_letter(i)
                              for col in sheet.column_dimensions.values() if col.hidden
                              for i in range(col.min, col.max + 1)}
            is_test_sheet = path.name == "isoweld Pull-through Values.xlsx" and sheet.title == "Values"
            for row in sheet.iter_rows():
                number = row[0].row
                if sheet.row_dimensions[number].hidden:
                    continue
                cells = [(column, cell.value) for cell in row
                         if cell.value is not None
                         and (column := get_column_letter(cell.column)) not in hidden_columns]
                if not cells:
                    continue
                locator = f"Sheet {sheet.title!r}, {cells[0][0]}{number}:{cells[-1][0]}{number}"
                if (is_test_sheet and not hidden_columns and number >= 12
                        and row[0].value in {"PVC", "TPO/FPO", "EPDM"} and row[1].value):
                    values = tuple(cell.value for cell in row[:14])
                    fields = [f"{key}: {value}" for key, value in zip(PULL_THROUGH_FIELDS, values)
                              if value is not None]
                    yield Passage("pull_through_test", f"Sheet 'Values', A{number}:N{number}",
                                  " | ".join(fields), pull_through=values)
                else:
                    text = " | ".join(f"{column}{number}: {value}" for column, value in cells)
                    yield from passages("sheet_row", locator, text)
    finally:
        workbook.close()


def word_passages(path):
    document = Document(path)
    heading = "Document body"
    paragraph_number = table_number = 0
    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            paragraph_number += 1
            if block.style and block.style.name.startswith("Heading") and block.text.strip():
                heading = block.text.strip()
            yield from passages("word_paragraph", f"{heading}, paragraph {paragraph_number}",
                                block.text)
        elif isinstance(block, Table):
            table_number += 1
            for number, row in enumerate(block.rows, 1):
                text = " | ".join(cell.text for cell in row.cells)
                if any(cell.text.strip() for cell in row.cells):
                    yield from passages("word_table", f"{heading}, table {table_number}, row {number}", text)


def slide_text(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from slide_text(shape.shapes)
        if shape.has_text_frame and shape.text.strip():
            yield shape.text
        if shape.has_table:
            for row in shape.table.rows:
                yield " | ".join(cell.text for cell in row.cells if not cell.is_spanned)


def slide_passages(path):
    for number, slide in enumerate(Presentation(path).slides, 1):
        locator = f"Slide {number}"
        if slide._element.get("show") == "0":
            yield Issue(locator, "Hidden slide omitted.")
            continue
        text = "\n".join(slide_text(slide.shapes))
        if text.strip():
            yield from passages("slide", locator, text)
        else:
            yield Issue(locator, "No extractable slide text.")


def text_passages(path):
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    for start in range(0, len(lines), 16):
        end = min(start + 16, len(lines))
        yield from passages("text", f"Lines {start + 1}–{end}", "\n".join(lines[start:end]))


def transcript_passages(path):
    text = path.read_text(encoding="utf-8-sig")
    cues = []
    for empty, group in groupby(text.splitlines(), key=lambda line: not line.strip()):
        if empty:
            continue
        lines = list(group)
        if len(lines) >= 3 and " --> " in lines[1]:
            start, end = lines[1].split(" --> ", 1)
            cues.append((start, end.split()[0], " ".join(lines[2:])))
    for start in range(0, len(cues), 10):
        segment = cues[start:start + 10]
        yield from passages("transcript", f"{segment[0][0]}–{segment[-1][1]}",
                            " ".join(cue[2] for cue in segment))


EXTRACTORS = {
    ".xlsx": excel_passages,
    ".docx": word_passages,
    ".pptx": slide_passages,
    ".txt": text_passages,
    ".srt": transcript_passages,
}
