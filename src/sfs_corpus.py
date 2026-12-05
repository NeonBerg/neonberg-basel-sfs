"""Build and query the private SFS SQLite corpus."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import NamedTemporaryFile

from corpus_codes import normalize_code


SCHEMA = Path(__file__).with_name("corpus_schema.sql")
PRODUCT_MARKERS = re.compile(r"\b[a-z][a-z0-9]*(?:[-‐‑–][a-z0-9]+)+[,.]?\d*(?:[x×]\d+)?",
                             re.IGNORECASE)
STOP_WORDS = set("""
 a an and are at can do does for from have how i in is it of on or the to use what which with
 auf aus bei das der die ein eine für gibt ich im in ist kann mit oder sind und von was welche
 avec dans de des du est et la le les ou pour quel quelle sur un une
 che con da dei del della di e il la le lo o per quale quali si su un una
""".split())

TERM_ALIASES = {
    "drehzahl": ("rpm", "rotational speed"),
    "holz": ("timber", "wood"),
    "gerät": ("tool", "screwdriver"),
    "setzen": ("installation",),
    "vorbohren": ("pre drilling",),
    "tülle": ("sleeve",),
    "tüllensystem": ("sleeve system",),
    "länge": ("length",),
    "materialnummer": ("material number",),
    "durchmesser": ("diameter",),
    "béton": ("concrete",),
    "épaisseur": ("thickness",),
    "longueur": ("length",),
    "calcestruzzo": ("concrete",),
    "spessore": ("thickness",),
    "lunghezza": ("length",),
}
SYSTEMS = {"isofast", "isotak", "isoweld"}


def sources(root):
    files = [p for p in root.rglob("*") if p.is_file()
             and all(not part.startswith(".") for part in p.relative_to(root).parts)]
    return sorted(files, key=lambda p: (p.suffix.lower() != ".srt", p.relative_to(root).as_posix()))


def source_metadata(path, relative):
    language = re.search(r"[_ ](dt[-_]en|EN|DE|FR|IT)(?=$|[_ ](?:V?\d))",
                         path.stem, re.IGNORECASE)
    revision = re.search(r"(?<![A-Za-z0-9])v\d+(?:\.\d+)*\b", path.stem, re.IGNORECASE)
    hint = language.group(1).upper().replace("DT", "DE").replace("_", "-") if language else None
    if relative.parts[0] == "Catalogues" and len(relative.parts) > 2:
        hint = relative.parts[1]
    return hint, revision.group().upper() if revision else None


def insert_passage(connection, document_id, relative, passage):
    evidence_id = connection.execute(
        "INSERT INTO evidence(document_id, kind, locator, part, text) VALUES (?, ?, ?, ?, ?)",
        (document_id, passage.kind, passage.locator, passage.part, passage.text),
    ).lastrowid
    searchable_source = f"{relative.as_posix()} {passage.locator}"
    connection.execute("INSERT INTO evidence_search(rowid, text, source) VALUES (?, ?, ?)",
                       (evidence_id, passage.text, searchable_source))
    if passage.variant:
        connection.execute("INSERT INTO product_variants VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                           (evidence_id, *passage.variant))
    if passage.material:
        connection.execute("INSERT INTO product_materials VALUES (?, ?, ?, ?, ?)",
                           (evidence_id, *passage.material))
    if passage.pull_through:
        connection.execute(
            "INSERT INTO pull_through_tests VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (evidence_id, *passage.pull_through),
        )


def ingest(connection, root):
    from corpus_extract import EXTRACTORS, Issue, pdf_passages

    seen_hashes = {}
    indexed_transcripts = {}
    for path in sources(root):
        relative = path.relative_to(root)
        collection = relative.parts[0] if len(relative.parts) > 1 else "(root)"
        suffix = path.suffix.lower()
        with path.open("rb") as stream:
            checksum = sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
            digest = checksum.hexdigest()
        previous = seen_hashes.get(digest)
        transcript = indexed_transcripts.get(relative.with_suffix(".srt"))
        canonical_id = None
        if suffix == ".txt" and transcript:
            status, canonical_id = "transcript_alternate", transcript
        elif previous:
            status, canonical_id = "duplicate", previous
        elif suffix in {".jpg", ".jpeg", ".png"}:
            status = "image_inventory"
        elif path.name == "DISCLAIMER_READ_FIRST.txt" and len(relative.parts) == 1:
            status = "terms_inventory"
        elif suffix == ".pdf" or suffix in EXTRACTORS:
            status = "pending"
        else:
            status = "unsupported"
        language, revision = source_metadata(path, relative)
        document_id = connection.execute(
            """INSERT INTO documents(path, collection, format, sha256, size_bytes,
                   language_hint, revision_hint, status, canonical_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (relative.as_posix(), collection, suffix[1:], digest, path.stat().st_size,
             language, revision, status, canonical_id),
        ).lastrowid
        if status != "pending":
            if status == "duplicate" and suffix == ".srt" and previous in indexed_transcripts.values():
                indexed_transcripts[relative] = previous
            seen_hashes.setdefault(digest, canonical_id or document_id)
            continue

        amount = 0
        try:
            items = pdf_passages(path, collection) if suffix == ".pdf" else EXTRACTORS[suffix](path)
            for item in items:
                if isinstance(item, Issue):
                    connection.execute("INSERT INTO extraction_issues VALUES (?, ?, ?)",
                                       (document_id, item.locator, item.message))
                else:
                    insert_passage(connection, document_id, relative, item)
                    amount += 1
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            connection.execute("INSERT INTO extraction_issues VALUES (?, NULL, ?)",
                               (document_id, f"{type(error).__name__}: {error}"))
            status = "partial" if amount else "error"
        else:
            status = "indexed" if amount else "no_usable_text"
        connection.execute("UPDATE documents SET status = ? WHERE id = ?", (status, document_id))
        if suffix == ".srt" and amount:
            indexed_transcripts[relative] = document_id
        if amount:
            seen_hashes[digest] = document_id


def build(root, destination):
    root, destination = root.resolve(), destination.resolve()
    repo_root = Path(__file__).resolve().parents[1]
    if not (root / "DISCLAIMER_READ_FIRST.txt").is_file():
        raise SystemExit("Point --source at the original SFS dataset directory.")
    if destination.is_relative_to(root) or destination.is_relative_to(repo_root):
        raise SystemExit("Put the database outside the dataset and submission repository.")
    if destination.suffix != ".sqlite":
        raise SystemExit("Use a destination file ending in .sqlite.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(prefix=".sfs-build-", dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with closing(sqlite3.connect(temporary)) as connection, connection:
            connection.executescript(SCHEMA.read_text(encoding="utf-8"))
            ingest(connection, root)
            connection.execute("INSERT INTO evidence_search(evidence_search) VALUES ('optimize')")
            connection.execute("INSERT INTO evidence_search(evidence_search) VALUES ('integrity-check')")
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("Database integrity check failed")
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def open_corpus(path):
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def lexical_hits(connection, expression, collection, limit):
    return connection.execute(
        """SELECT e.id, e.kind, e.locator, e.part, e.text, e.source, e.collection,
                  e.language_hint, e.revision_hint, bm25(evidence_search, 1.0, 2.0) AS rank
           FROM evidence_search JOIN cited_evidence e ON e.id = evidence_search.rowid
           WHERE evidence_search MATCH ? AND (? IS NULL OR e.collection = ?)
           ORDER BY rank, e.id LIMIT ?""",
        (expression, collection, collection, limit),
    )


def search(connection, question, limit=5, collection=None):
    words = re.findall(r"[^\W_]+", question.casefold())
    keywords = list(dict.fromkeys(word for word in words
                                  if word not in STOP_WORDS and (len(word) > 1 or word.isdigit())))
    identifiers = [code.casefold() for code in PRODUCT_MARKERS.findall(question)
                   if any(char.isdigit() for char in code)]
    phrases = [" ".join(re.findall(r"[^\W_]+", code)) for code in identifiers]
    aliases = [alias for word in keywords for alias in TERM_ALIASES.get(word, ())]
    terms = list(dict.fromkeys([*phrases, *keywords, *aliases]))[:40]
    if not terms:
        return []
    expression = " OR ".join(f'"{term}"' for term in terms)
    candidates = {row["id"]: dict(row) for row in
                  lexical_hits(connection, expression, collection, max(100, limit * 4))}
    system_names = SYSTEMS.intersection(keywords)
    if len(system_names) > 1:
        all_systems = " AND ".join(f'"{name}"' for name in sorted(system_names))
        for row in lexical_hits(connection, all_systems, collection, 80):
            candidates.setdefault(row["id"], dict(row))
    for phrase in dict.fromkeys(phrases):
        for row in lexical_hits(connection, f'source : "{phrase}"', collection, 80):
            if row["id"] not in candidates:
                hit = dict(row)
                hit["rank"] = 0.0
                candidates[row["id"]] = hit

    normalized_codes = [normalize_code(code) for code in identifiers]
    for hit in candidates.values():
        filename = Path(hit["source"]).name
        source_code = normalize_code(filename)
        matches_code = any(re.search(rf"(?<![a-z0-9-]){re.escape(code)}(?![0-9])",
                                     source_code) for code in normalized_codes)
        if matches_code:
            hit["rank"] -= 9
            if hit["collection"] == "Product Sheets":
                hit["rank"] -= 6
        body = hit["text"].casefold()
        if len(system_names) > 1 and system_names.issubset(set(re.findall(r"[^\W_]+", body))):
            hit["rank"] -= 4
            if "overview" in filename.casefold():
                hit["rank"] -= 12
    return sorted(candidates.values(), key=lambda hit: (hit["rank"], hit["id"]))[:limit]


def lookup(connection, code_or_number):
    normalized = normalize_code(code_or_number)
    rows = connection.execute(
        """SELECT v.*, e.source, e.locator, e.revision_hint
           FROM product_variants v JOIN cited_evidence e ON e.id = v.evidence_id
           WHERE v.material_number = ? OR v.normalized_code = ? OR v.normalized_family = ?
           ORDER BY e.source, v.length_mm, v.code""",
        (code_or_number.strip(), normalized, normalized),
    )
    return [dict(row) for row in rows]


def stats(connection):
    return {
        "files": connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0],
        "by_format": dict(connection.execute(
            "SELECT format, COUNT(*) FROM documents GROUP BY format")),
        "by_status": dict(connection.execute(
            "SELECT status, COUNT(*) FROM documents GROUP BY status")),
        "evidence": dict(connection.execute(
            "SELECT kind, COUNT(*) FROM evidence GROUP BY kind")),
        "issues": dict(connection.execute(
            "SELECT issue, COUNT(*) FROM extraction_issues GROUP BY issue")),
        "membranes": dict(connection.execute(
            "SELECT membrane_type, COUNT(*) FROM pull_through_tests GROUP BY membrane_type")),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build_parser = commands.add_parser("build", help="build the database from the local source files")
    build_parser.add_argument("--source", type=Path, required=True)
    build_parser.add_argument("--out", type=Path, required=True)
    for name in ("search", "lookup", "stats"):
        command = commands.add_parser(name)
        command.add_argument("database", type=Path)
        if name == "search":
            command.add_argument("question")
            command.add_argument("--limit", type=int, default=5, choices=range(1, 51),
                                 metavar="1..50")
            command.add_argument("--collection")
        if name == "lookup":
            command.add_argument("code_or_number")
    args = parser.parse_args()
    if args.command == "build":
        build(args.source, args.out)
        print(f"Built {args.out}", file=sys.stderr)
        args.database = args.out
    with closing(open_corpus(args.database)) as connection:
        if args.command == "search":
            result = search(connection, args.question, args.limit, args.collection)
        elif args.command == "lookup":
            result = lookup(connection, args.code_or_number)
        else:
            result = stats(connection)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
