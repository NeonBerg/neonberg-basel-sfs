"""Contract constants and deterministic helpers (KB contract v1.1, Part 1).

Everything here is derived/deterministic: no network, no models. Raw strings are always kept by callers.
Bounding boxes everywhere are PDF points with a TOP-LEFT origin: [x0, top, x1, bottom].
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from dataclasses import dataclass, field

SCHEMA_VERSION = "1.1"

# Nitish's mandatory chunk interface: exact names and order.
NITISH_KEYS = ["doc_id", "doc_title", "doc_type", "language", "version", "date",
               "file_path", "page", "section", "products", "text"]
NITISH_TYPES = {"doc_id": (str,), "doc_title": (str, type(None)), "doc_type": (str,), "language": (str,),
                "version": (str, type(None)), "date": (str, type(None)), "file_path": (str,),
                "page": (int, type(None)), "section": (str, type(None)), "products": (list,), "text": (str,)}

DOC_TYPES = {"catalogue", "product_sheet", "fr_info", "dop", "eta", "certificate", "warranty", "environmental",
             "manual", "calculation_guide", "sds", "training", "presentation", "transcript", "excel", "image", "other"}
PROVENANCE = {"extracted", "derived", "inferred", "generated"}
VSTATUS = {"verified", "unverified", "failed"}
PAGE_STATUS = {"ok", "partial", "failed", "blank"}


# ----------------------------------------------------------------------------- ids
def doc_id(sha256: str) -> str:
    return "d_" + sha256[:16]


def page_id(did: str, page: int) -> str:
    return f"{did}:p{page:04d}"


def short_hash(*parts) -> str:
    return hashlib.sha1("\x1f".join(map(str, parts)).encode("utf-8")).hexdigest()[:16]


def norm_lang(code: str | None) -> str:
    if not code:
        return "UNKNOWN"
    return code.split("-")[0].upper()


# ----------------------------------------------------------------------------- tokens
@dataclass
class TokenCounter:
    """Configurable token counter. 'chars4' = ceil(len/4) approximation (recorded in run.json).
    Plug a real tokenizer with mode='callable' and fn=<callable(str)->int> once Nitish fixes the embedding model."""
    mode: str = "chars4"
    fn: object = None

    def __call__(self, text: str) -> int:
        if self.mode == "callable" and self.fn is not None:
            return int(self.fn(text))
        return math.ceil(len(text) / 4)


@dataclass
class ChunkConfig:
    min_tokens: int = 512
    max_tokens: int = 768
    overlap_tokens: int = 80
    heading_break_min_tokens: int = 200     # start a new chunk at a heading once the current one has this many tokens
    tokenizer: TokenCounter = field(default_factory=TokenCounter)


# ----------------------------------------------------------------------------- doc_type (rule-derived)
_DOC_TYPE_RULES = [
    ("dop", r"declaration of performance|leistungserkl[äa]rung|d[ée]claration des performances|dichiarazione di prestazione|\bdop\b"),
    ("eta", r"european technical assessment|europ[äa]ische technische bewertung|[ée]valuation technique europ[ée]enne|"
            r"valutazione tecnica europea|\beta[-\s]?\d{2}/\d{3,4}"),
    ("sds", r"safety data sheet|sicherheitsdatenblatt|fiche de donn[ée]es de s[ée]curit[ée]|scheda (dei dati )?di sicurezza|\bsds\b|\bmsds\b"),
    ("environmental", r"environmental product declaration|umwelt-?produktdeklaration|\bepd\b|\breach\b|\brohs\b|conflict minerals"),
    ("warranty", r"warranty|garantie|gew[äa]hrleistung|garanzia"),
    ("certificate", r"certificat|zertifikat|certificate|certificato|zulassung|\babz\b|approval|agr[ée]ment|test report|"
                    r"pr[üu]fbericht|rapport d'essai|rapporto di prova|avis technique|konformit[äa]t|conformity"),
    ("manual", r"installation|montage|mounting|assembly instruction|anleitung|instructions?\b|mode d'emploi|notice de pose|"
               r"istruzioni|user manual|bedienungsanleitung|operating"),
    ("calculation_guide", r"design guide|bemessung|calculation|berechnung|planning guide|planungshilfe|dimensionnement|"
                          r"dimensionamento|load table|lasttabelle"),
    ("product_sheet", r"data ?sheet|product ?sheet|produktblatt|datenblatt|fiche technique|fiche produit|scheda tecnica|product information|"
                      r"produktinformation|technical data|technische daten|donn[ée]es techniques|dati tecnici"),
    ("catalogue", r"catalog|katalog|catalogo|brochure|brosch[üu]re|flyer|prospekt|leaflet|product range|sortiment|gamme"),
    ("training", r"training|schulung|formation|webinar|tutorial|e-?learning"),
]
_DOC_TYPE_RES = [(n, re.compile(p, re.IGNORECASE)) for n, p in _DOC_TYPE_RULES]


def classify_doc_type(file_name: str, first_pages_text: str, folder_path: str, title: str = "") -> tuple[str, str]:
    """Return (doc_type, rule) using the extracted title, then file name, then first pages, then folder path.
    'other' if nothing matches. Rule-derived (provenance 'derived'); a private manual override list may correct it."""
    for source, text in (("title", title or ""), ("file_name", file_name.replace("_", " ")),
                         ("first_pages", first_pages_text), ("folder_path", folder_path.replace("_", " "))):
        for name, rx in _DOC_TYPE_RES:
            if rx.search(text or ""):
                return name, f"kw:{source}"
    return "other", "none"


# ----------------------------------------------------------------------------- identifiers
ARTICLE_LABEL = re.compile(r"(art(?:ikel)?\.?\s*-?\s*n(?:r|o|um)\.?|article\s*(?:no|number|n°)|item\s*no|order\s*no|"
                           r"bestell-?\s*nr|r[ée]f(?:[ée]rence)?\.?|codice|n°\s*art|part\s*no)", re.IGNORECASE)
ARTICLE_NO = re.compile(r"(?<![\d.,/\-])\d{7,8}(?![\d.,/\-]?\d)")
DESIGNATION = re.compile(r"(?<![\w\-])(?=[A-Z0-9\-]*[A-Z])(?=[A-Z0-9\-]*\d)[A-Z][A-Z0-9]*(?:-[A-Z0-9]+(?:[.,]\d+)?)+(?![\w\-])")
_NOT_PRODUCT = re.compile(r"^(EN|ISO|DIN|ETA|EAD|DOP|CE|NB|EOTA|ASTM|ANSI|SIA|DIBT|ABZ|UL|FM|IEC|VDE|EC|EU|NF|BS|UNI|SN|"
                          r"AISI|DIN-EN|EN-ISO|ISO-EN|PAGE|SEITE)\b|^C\d{2}-\d{2}$|^S\d{3}", re.IGNORECASE)


def find_products(text: str, id_column_values: list[str] | None = None) -> tuple[list[str], list[str]]:
    """Return (products, candidates). products = article numbers next to an article-number label or from an
    identifier table column (strict). candidates = other identifier-shaped tokens (derived, unverified)."""
    strict: list[str] = []
    for line in text.splitlines():
        m = ARTICLE_LABEL.search(line)
        if m:
            for n in ARTICLE_NO.findall(line[m.end(): m.end() + 60]):
                strict.append(n)
    for v in id_column_values or []:
        v = v.strip()
        if v:
            strict.append(v)
    cand = set(ARTICLE_NO.findall(text)) | {d for d in DESIGNATION.findall(text) if not _NOT_PRODUCT.search(d)}
    strict_u = list(dict.fromkeys(strict))
    return strict_u, sorted(cand - set(strict_u))


def normalize_product_code(raw: str) -> str:
    """Shared deterministic product-code key. Keeps variant distinctions (6.1 != 6.10, 25 != 32);
    only removes presentation differences: case, dash variants, decimal comma, ×/x between digits, spacing.
      'QX-6,1' / 'qx 6.1' / 'QX–6,1' -> 'QX-6.1'      'XF-100-5,5 x 25' -> 'XF-100-5.5X25'
    The original designation is always stored next to the key."""
    s = unicodedata.normalize("NFKC", raw or "").upper().strip()
    s = re.sub(r"[‐-―−]", "-", s)
    s = re.sub(r"(?<=\d)\s*[X×]\s*(?=\d)", "X", s)
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)
    s = re.sub(r"\s*([\-/.])\s*", r"\1", s)
    return re.sub(r"\s+", "-", s)


def product_key(raw: str) -> str:
    return "pk_" + normalize_product_code(raw)


# ----------------------------------------------------------------------------- table row roles
REFERENCE_KW = re.compile(
    r"compatib|kompatib|suitable for|geeignet f[üu]r|passend|convient|adatt[oi]|accessor|zubeh[öo]r|accessoire|"
    r"in combination|in kombination|combin|use with|for use with|[àa] utiliser avec|da usare con|"
    r"setting tool|setzwerkzeug|setzger[äa]t|outil de pose|utensile", re.IGNORECASE)


def table_role(caption: str | None, header_text: str, section: str | None, doc_type: str, has_id_column: bool) -> tuple[str, str]:
    """Derived row role for all body rows of a table: 'reference' (compatibility/accessory rows that point to other
    products), 'defining' (the document's own product specification rows), else 'unknown'. Returns (role, rule)."""
    for src, text in (("caption", caption), ("header", header_text), ("section", section)):
        if text and REFERENCE_KW.search(text):
            return "reference", f"kw:{src}"
    if has_id_column and doc_type in ("product_sheet", "catalogue"):
        return "defining", "id_column_in_product_document"
    return "unknown", "none"


UNIT_ALIASES = {"mm": "mm", "cm": "cm", "m": "m", "µm": "µm", "um": "µm", "kn": "kN", "n": "N", "nm": "Nm", "n·m": "Nm",
                "n/mm2": "N/mm²", "n/mm²": "N/mm²", "mpa": "MPa", "gpa": "GPa", "kg": "kg", "g": "g", "°c": "°C", "%": "%",
                "mm2": "mm²", "mm²": "mm²", "m2": "m²", "m²": "m²", "kn/m": "kN/m", "kg/m": "kg/m", "bar": "bar",
                "in": "in", "inch": "in", "pcs": "pcs", "stk": "pcs", "stk.": "pcs", "st.": "pcs", "rpm": "rpm",
                "u/min": "rpm", "min-1": "rpm", "s": "s", "min": "min", "hv": "HV", "hrc": "HRC"}
_UNIT_IN_HEADER = re.compile(r"\[([^\]]{1,12})\]|\(([^)]{1,12})\)|\bin\s+(mm|cm|kN|N|Nm|kg|%)\b")


def header_unit(header: str) -> tuple[str | None, str | None]:
    """(unit_raw, unit_normalized) from a column header like 'L [mm]' / 'Länge (mm)' / 'Load in kN'."""
    for m in _UNIT_IN_HEADER.finditer(header or ""):
        raw = next(g for g in m.groups() if g)
        norm = UNIT_ALIASES.get(raw.strip().lower())
        if norm or re.fullmatch(r"[A-Za-zµ°%/²·\-]{1,8}", raw.strip()):
            return m.group(0), norm
    return None, None


def is_identifier_column(header: str, values: list[str]) -> bool:
    vals = [v.strip() for v in values if v and v.strip()]
    if len(vals) < 2:
        return False
    if ARTICLE_LABEL.search(header or ""):
        return sum(1 for v in vals if re.fullmatch(r"[A-Za-z0-9.\-/ ]{4,30}", v) and re.search(r"\d", v)) >= 0.8 * len(vals)
    return sum(1 for v in vals if ARTICLE_NO.fullmatch(v)) >= 0.8 * len(vals) and len(set(vals)) >= 0.9 * len(vals)


# ----------------------------------------------------------------------------- dates & versions
_MONTHS = {m: i for i, names in enumerate([
    ("january", "januar", "janvier", "gennaio", "jan"), ("february", "februar", "février", "fevrier", "febbraio", "feb"),
    ("march", "märz", "maerz", "mars", "marzo", "mar"), ("april", "avril", "aprile", "apr"),
    ("may", "mai", "maggio"), ("june", "juni", "juin", "giugno", "jun"), ("july", "juli", "juillet", "luglio", "jul"),
    ("august", "août", "aout", "agosto", "aug"), ("september", "septembre", "settembre", "sep", "sept"),
    ("october", "oktober", "octobre", "ottobre", "oct", "okt"), ("november", "novembre", "nov"),
    ("december", "dezember", "décembre", "decembre", "dicembre", "dec", "dez")], 1) for m in names}
DATE_LABEL = re.compile(r"\b(date|datum|dated|issued?|issue date|ausgabe|stand|edition|édition|edizione|data|"
                        r"date d'émission|revision date|version date|erstellt|valid from|g[üu]ltig ab)\b", re.IGNORECASE)
_D_DMY = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b")
_D_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_D_SLASH = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_D_MY = re.compile(r"\b(\d{1,2})[./](\d{4})\b")
_D_NAME = re.compile(r"\b([A-Za-zÀ-ÿ]{3,10})\.?\s+(\d{4})\b")
VERSION_RE = re.compile(r"\b(?:version|vers\.|rev(?:ision)?\.?)\s*[:.]?\s*(v?\d+(?:\.\d+)*[a-z]?)\b|\b(V\d+(?:\.\d+)+)\b",
                        re.IGNORECASE)


def parse_date(s: str, lang: str = "UNKNOWN") -> tuple[str | None, str | None, str | None]:
    """Return (iso, precision, raw) for the first date in s; ambiguous slash dates -> (None, 'ambiguous', raw)."""
    for rx, kind in ((_D_ISO, "iso"), (_D_DMY, "dmy"), (_D_SLASH, "slash"), (_D_NAME, "name"), (_D_MY, "my")):
        m = rx.search(s)
        if not m:
            continue
        raw = m.group(0)
        try:
            if kind == "iso":
                y, mo, d = map(int, m.groups())
            elif kind == "dmy":
                d, mo, y = map(int, m.groups())
            elif kind == "slash":
                a, b, y = map(int, m.groups())
                if a > 12 >= b:
                    d, mo = a, b
                elif b > 12 >= a:
                    mo, d = a, b
                elif lang in ("DE", "FR", "IT"):
                    d, mo = a, b
                else:
                    return None, "ambiguous", raw
            elif kind == "name":
                mo = _MONTHS.get(m.group(1).lower())
                if not mo:
                    continue
                y = int(m.group(2))
                if 1950 <= y <= 2100:
                    return f"{y:04d}-{mo:02d}", "month", raw
                continue
            else:
                mo, y = map(int, m.groups())
                if 1 <= mo <= 12 and 1950 <= y <= 2100:
                    return f"{y:04d}-{mo:02d}", "month", raw
                continue
            if 1 <= mo <= 12 and 1 <= d <= 31 and 1950 <= y <= 2100:
                return f"{y:04d}-{mo:02d}-{d:02d}", "day", raw
        except ValueError:
            continue
    return None, None, None


def find_doc_date(lines: list[tuple[int, str]], lang: str) -> dict:
    """lines: (page, text). Only dates on a line carrying a date label are used (never file metadata)."""
    for page, text in lines:
        if DATE_LABEL.search(text):
            iso, prec, raw = parse_date(text, lang)
            if raw:
                return {"date": iso, "date_raw": raw, "date_precision": prec, "date_source": f"page {page}: labelled line"}
    return {"date": None, "date_raw": None, "date_precision": None, "date_source": None}


FILE_VERSION_RE = re.compile(r"(?:^|[_\-\s])((?:V|Rev\.?\s?)\d+(?:[._]\d+)*)(?=$|[_\-\s])", re.IGNORECASE)


def find_doc_version(lines: list[tuple[int, str]], file_name: str = "") -> dict:
    """Version from an explicitly labelled line in the document, else from an explicit file-name pattern
    (e.g. '_V3.01', '-Rev2'). Never from dates or file metadata. Provenance recorded in version_source."""
    for page, text in lines:
        m = VERSION_RE.search(text)
        if m:
            raw = m.group(0).strip()
            if _D_DMY.search(raw) or _D_ISO.search(raw):
                continue
            return {"version": raw, "version_source": f"page {page}"}
    m = FILE_VERSION_RE.search(re.sub(r"\.[A-Za-z0-9]{2,4}$", "", file_name or ""))
    if m:
        return {"version": m.group(1), "version_source": "file_name"}
    return {"version": None, "version_source": None}
