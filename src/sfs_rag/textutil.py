"""Product-code normalisation, product tagging, language detection, document titles."""
import re
from functools import lru_cache
from pathlib import PurePosixPath

_DASHES = "‐‑‒–—−"


def norm_code(s: str) -> str:
    """'BS-6,1×300' / 'BS-6.1x300' / 'bs 6,1 x 300' -> 'bs-6.1x300'."""
    s = s.strip().lower()
    for d in _DASHES:
        s = s.replace(d, "-")
    s = s.replace("×", "x").replace(",", ".")
    s = re.sub(r"\s*x\s*(?=\d)", "x", s)
    s = re.sub(r"\s+", "", s)
    return s


def code_pattern(code: str) -> re.Pattern:
    """Regex that finds a product family code in free text, tolerant to ',' vs '.', dashes and spaces."""
    n = norm_code(code)
    parts = []
    for ch in n:
        if ch == ".":
            parts.append(r"[.,]")
        elif ch == "-":
            parts.append(r"[-‐-—\s]?")
        elif ch == "/":
            parts.append(r"\s?/\s?")
        else:
            parts.append(re.escape(ch))
    # must not be glued to further letters/digits (avoid 'BS-6.1' matching inside 'BS-6.15')
    return re.compile(r"(?<![A-Za-z0-9])" + "".join(parts) + r"(?![0-9]|[.,][0-9])", re.IGNORECASE)


MATNO_RE = re.compile(r"(?<!\d)(1\d{6}|2\d{6})(?!\d)")


def material_numbers(text: str) -> list[str]:
    return sorted(set(MATNO_RE.findall(text.replace(" ", " "))))


# ---------- language ----------
_LANG_MAP = {
    "ENGLISH": "EN", "GERMAN": "DE", "FRENCH": "FR", "ITALIAN": "IT", "DUTCH": "NL", "DANISH": "DA",
    "SPANISH": "ES", "HUNGARIAN": "HU", "CZECH": "CS", "BOKMAL": "NO", "NYNORSK": "NO", "SWEDISH": "SV",
    "POLISH": "PL", "PORTUGUESE": "PT", "FINNISH": "FI", "ROMANIAN": "RO", "SLOVAK": "SK", "SLOVENE": "SL",
    "CROATIAN": "HR", "ESTONIAN": "ET", "LATVIAN": "LV", "LITHUANIAN": "LT", "GREEK": "EL", "BULGARIAN": "BG",
    "TURKISH": "TR", "RUSSIAN": "RU",
}


@lru_cache(maxsize=1)
def _detector():
    from lingua import Language, LanguageDetectorBuilder

    langs = [getattr(Language, k) for k in _LANG_MAP if hasattr(Language, k)]
    return LanguageDetectorBuilder.from_languages(*langs).with_minimum_relative_distance(0.15).build()


def detect_language(text: str) -> str:
    letters = re.sub(r"[^A-Za-zÀ-ÿĀ-žΑ-ωА-я\s]", " ", text)
    if len(re.findall(r"[A-Za-zÀ-ÿĀ-žΑ-ωА-я]{3,}", letters)) < 4:
        return "UNKNOWN"
    lang = _detector().detect_language_of(letters[:2000])
    return _LANG_MAP.get(lang.name, "UNKNOWN") if lang else "UNKNOWN"


def junk_ratio(text: str) -> float:
    toks = text.split()
    if not toks:
        return 1.0
    bad = sum(1 for t in toks if not re.search(r"[A-Za-zÀ-ÿ0-9]{2,}", t))
    return bad / len(toks)


# ---------- titles ----------
_CATALOGUE_TITLES = {
    "DE": "SFS Flachdach-Katalog 2025 | DE",
    "FR": "SFS Catalogue Etanchéité 2025 | FR",
    "IT": "SFS Catalogo Coperture piane 2025 | IT",
}


def _comma_decimals(s: str) -> str:
    return re.sub(r"(?<=\d)\.(?=\d)", ",", s)


def clean_title(source_path: str, category: str) -> str:
    """Human citation title, close to SFS's format: 'Product Sheet BS-6,1 | EN | V3.01'."""
    p = PurePosixPath(source_path)
    stem = p.stem
    if category == "catalogues":
        lang = p.parts[1] if len(p.parts) > 2 else ""
        return _CATALOGUE_TITLES.get(lang, stem)
    toks = stem.split("_")
    # 'FR' in SFS file names means "Flat Roof" (FR_Info, FR fastening systems), not French.
    lang = next((t for t in reversed(toks) if t.upper() in {"EN", "DE", "IT"}), None)
    ver = next((t for t in toks if re.fullmatch(r"V\d+(\.\d+)*", t)), None)
    rest = [t for t in toks if t not in (lang, ver)]
    if category == "product_sheets" and "Product Sheet" in rest:
        rest.remove("Product Sheet")
        name = "Product Sheet " + _comma_decimals(" ".join(rest))
    elif category == "declarations_of_performance":
        name = "Declaration of Performance " + " ".join(t for t in rest if "Declaration" not in t)
    else:
        name = " ".join(rest)
    name = re.sub(r"\s+", " ", name).strip()
    return " | ".join(x for x in (name, lang.upper() if lang else None, ver) if x)
