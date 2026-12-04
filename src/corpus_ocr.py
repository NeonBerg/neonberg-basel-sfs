"""Capture visible text from textless PDF pages and source images with local OCR."""

import argparse
from collections import defaultdict
from contextlib import closing
from itertools import groupby
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from corpus_export import clean_text
from sfs_corpus import open_corpus


def run_ocr(connection, source, engine, only_path=None):
    from PIL import Image, ImageOps
    import pypdfium2

    no_text = connection.execute(
        """SELECT d.path, i.locator
           FROM extraction_issues i JOIN documents d ON d.id=i.document_id
           WHERE d.format='pdf' AND i.issue LIKE 'No text layer detected.%'
           ORDER BY d.path, CAST(substr(i.locator, 10) AS INTEGER)"""
    )
    candidates = {(row["path"], row["locator"]) for row in no_text}
    usable = defaultdict(bool)
    for row in connection.execute(
        """SELECT d.path, e.locator, e.text FROM evidence e JOIN documents d ON e.document_id=d.id
           WHERE e.kind='pdf_text'"""
    ):
        key = row["path"], row["locator"]
        usable[key] |= bool(clean_text(row["text"]).strip())
    candidates.update(key for key, contains_text in usable.items() if not contains_text)
    pages = sorted((path, locator) for path, locator in candidates if only_path in {None, path})

    images = connection.execute(
        "SELECT path FROM documents WHERE status='image_inventory' ORDER BY path"
    )

    with TemporaryDirectory(prefix="sfs-ocr-") as temp:
        image_path = Path(temp) / "page.png"
        with subprocess.Popen([str(engine)], text=True, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, encoding="utf-8") as process:
            def recognize(path, locator):
                process.stdin.write(json.dumps(str(image_path)) + "\n")
                process.stdin.flush()
                line = process.stdout.readline()
                if not line:
                    raise RuntimeError("Local OCR process stopped without returning a result.")
                value = json.loads(line)
                if value.get("path") != str(image_path):
                    raise RuntimeError("OCR result does not match the rendered input.")
                detections = value.get("lines", [])
                # Vision returns normalized coordinates with the origin at the lower left.
                detections.sort(key=lambda item: (-round(item["box"][1] + item["box"][3], 2),
                                                   item["box"][0]))
                return {"path": path, "locator": locator, "engine": "apple_vision",
                        "status": "error" if "error" in value else
                                  "text_detected" if detections else "no_text_detected",
                        "lines": detections, **({"error": value["error"]} if "error" in value else {})}

            for path, rows in groupby(pages, key=lambda row: row[0]):
                with pypdfium2.PdfDocument(source / path) as pdf:
                    for _, locator in rows:
                        number = int(locator.rsplit(" ", 1)[1])
                        page = pdf[number - 1]
                        try:
                            scale = min(2.8, 2600 / max(page.get_size()))
                            bitmap = page.render(scale=scale, draw_annots=True)
                            try:
                                bitmap.to_pil().save(image_path)
                            finally:
                                bitmap.close()
                        finally:
                            page.close()
                        yield recognize(path, locator)
            for row in images:
                path = row["path"]
                if only_path not in {None, path}:
                    continue
                with Image.open(source / path) as original:
                    image = ImageOps.exif_transpose(original)
                    image.thumbnail((2400, 2400))
                    image.save(image_path)
                yield recognize(path, "Image")
            process.stdin.close()
            if process.wait() != 0:
                raise RuntimeError("Local OCR process exited with an error.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--engine", required=True, type=Path)
    parser.add_argument("--only-path", help="process a single original relative path")
    args = parser.parse_args()
    with closing(open_corpus(args.database)) as connection:
        for result in run_ocr(connection, args.source.resolve(), args.engine.resolve(), args.only_path):
            print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
