"""Normalize punctuation and casing in SFS product codes."""

import re
import unicodedata


def normalize_code(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    value = re.sub(r"[‐‑‒–—−]", "-", value).replace("×", "x")
    value = re.sub(r"(?<=\d)[,_](?=\d)", ".", value)
    return re.sub(r"\s+", "", value).strip("*")
