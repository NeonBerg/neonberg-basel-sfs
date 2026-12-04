"""Build a fully synthetic 5-page test PDF (fictitious content only; safe to commit).

p1: title 20pt, heading 14pt, body 10pt incl. 'Art.-Nr. 9900123', 'Date: 01.03.2024', 'Version V3.01',
    caption + ruled 3x3 table + footnote '1) ...', printed page number '1' in the footer
p2: heading + long 8pt text (forces a size split with overlap), printed page number '2'
p3: running header text only + many vector paths (content not in the text layer), printed page number '3'
p4: image-only page (simulated scan, no text layer)
p5: blank page
"""
from __future__ import annotations

import io
from pathlib import Path

W, H = 595, 842


def _esc(s: str) -> bytes:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _text(x, y, size, s, font="F1") -> bytes:
    return b"BT /%s %d Tf %d %d Td (" % (font.encode(), size, x, y) + _esc(s) + b") Tj ET"


def _page1() -> bytes:
    ops = [_text(50, 780, 20, "Synthetic Product Sheet XF-100", "F2"),
           _text(50, 740, 14, "Product Range", "F2"),
           _text(50, 715, 10, "The XF-100 fastener is a fictitious product used only for automated tests."),
           _text(50, 701, 10, "Art.-Nr. 9900123 is the standard variant for steel substructures."),
           _text(50, 687, 10, "All values in this sheet are invented and carry no technical meaning."),
           _text(50, 520, 10, "Technical data XF-100"),
           b"0.8 w"]
    for y in (500, 480, 460, 440):
        ops.append(b"50 %d m 450 %d l S" % (y, y))
    for x in (50, 200, 330, 450):
        ops.append(b"%d 500 m %d 440 l S" % (x, x))
    rows = [("Art.-Nr.", "Length [mm]", "Material"), ("9900123", "25", "A2"), ("9900124", "32", "A4")]
    for k, row in enumerate(rows):
        y = 486 - 20 * k
        for x, v in zip((55, 205, 335), row):
            ops.append(_text(x, y, 9, v))
    ops += [_text(50, 425, 8, "1) for steel substructure t >= 1,5 mm"),
            _text(50, 60, 8, "Date: 01.03.2024   Version V3.01"),
            _text(297, 30, 9, "1")]
    return b"\n".join(ops)


LONG = ("Installation step text for the fictitious XF-100 fastener. Pre-drill where required and keep the "
        "setting tool perpendicular to the surface. ")


def _page2() -> bytes:
    ops = [_text(50, 790, 14, "Installation", "F2")]
    y = 770
    for i in range(68):
        ops.append(_text(50, y, 8, f"{i + 1:02d} " + LONG[:95]))
        y -= 10
    ops.append(_text(297, 30, 9, "2"))
    return b"\n".join(ops)


def _page_sparse() -> bytes:
    """Only a running header line as text; the 'content' is vector paths (like text converted to outlines)."""
    ops = [_text(50, 810, 9, "Running header of the synthetic sheet"), b"0.5 w"]
    for i in range(160):
        x, y = 60 + (i % 20) * 24, 700 - (i // 20) * 40
        ops.append(b"%d %d m %d %d l S" % (x, y, x + 18, y + 12))
    ops.append(_text(297, 30, 9, "3"))
    return b"\n".join(ops)


def _build_text_pdf(streams: list[bytes]) -> bytes:
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for s in streams:
        page_no = len(objs) + 1
        kids.append(page_no)
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                    b"/Contents %d 0 R >>" % (W, H, page_no + 1))
        objs.append(b"<< /Length %d >>\nstream\n" % len(s) + s + b"\nendstream")
    objs[1] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % len(kids)
    out, offs = [b"%PDF-1.7\n"], []
    for k, o in enumerate(objs, 1):
        offs.append(sum(len(x) for x in out))
        out.append(b"%d 0 obj\n" % k + o + b"\nendobj\n")
    xref = sum(len(x) for x in out)
    out.append(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    out += [b"%010d 00000 n \n" % o for o in offs]
    out.append(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref))
    return b"".join(out)


def _page_merged() -> bytes:
    """Table with a vertically merged first header cell and a horizontally merged 'Dimensions [mm]' header;
    caption marks it as a compatibility (reference) table."""
    ops = [_text(50, 780, 18, "Synthetic Product Sheet ZZ-7", "F2"),
           _text(50, 520, 10, "Compatible setting tools for ZZ-7"), b"0.8 w"]
    ops += [b"50 500 m 450 500 l S", b"200 480 m 450 480 l S"]          # row 0/1 split only right of column 0
    for y in (460, 440, 420):
        ops.append(b"50 %d m 450 %d l S" % (y, y))
    ops += [b"50 500 m 50 420 l S", b"200 500 m 200 420 l S", b"450 500 m 450 420 l S",
            b"330 480 m 330 420 l S"]                                       # col 1/2 split only below the merged header
    ops += [_text(55, 476, 9, "Art.-Nr."), _text(205, 486, 9, "Dimensions [mm]"),
            _text(205, 466, 9, "d"), _text(335, 466, 9, "L"),
            _text(55, 446, 9, "9900200"), _text(205, 446, 9, "5,5"), _text(335, 446, 9, "25"),
            _text(55, 426, 9, "9900201"), _text(205, 426, 9, "6,3"), _text(335, 426, 9, "32")]
    return b"\n".join(ops)


def _page_external_header() -> bytes:
    """Column headings printed ABOVE the ruled grid; the grid itself holds only data rows."""
    ops = [_text(50, 560, 10, "Dimensions ZZ-7"),
           _text(55, 506, 9, "Art.-Nr."), _text(205, 506, 9, "d [mm]"), _text(335, 506, 9, "L [mm]"), b"0.8 w"]
    for y in (500, 480, 460):
        ops.append(b"50 %d m 450 %d l S" % (y, y))
    for x in (50, 200, 330, 450):
        ops.append(b"%d 500 m %d 460 l S" % (x, x))
    ops += [_text(55, 486, 9, "9900300"), _text(205, 486, 9, "4,8"), _text(335, 486, 9, "19"),
            _text(55, 466, 9, "9900301"), _text(205, 466, 9, "4,8"), _text(335, 466, 9, "25")]
    return b"\n".join(ops)


def build_merged(path: Path) -> Path:
    """p1: merged-header reference table; p2: external-header spec table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_build_text_pdf([_page_merged(), _page_external_header()]))
    return path


def build(path: Path) -> Path:
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw

    path.parent.mkdir(parents=True, exist_ok=True)
    base = pdfium.PdfDocument(_build_text_pdf([_page1(), _page2(), _page_sparse()]))
    img = Image.new("RGB", (1240, 1754), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([80, 80, 1160, 1670], outline="black", width=6)
    for y in range(200, 1600, 60):
        d.line([150, y, 1090, y], fill="gray", width=8)     # looks like text lines, but no text layer
    buf = io.BytesIO()
    img.save(buf, "PDF", resolution=150)
    scan = pdfium.PdfDocument(buf.getvalue())
    base.import_pages(scan, pages=[0], index=3)
    base.new_page(W, H)
    base.save(str(path))
    base.close()
    scan.close()
    return path
