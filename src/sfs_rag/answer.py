"""End-to-end answer: route -> rewrite -> retrieve -> Apertus answer -> checks -> confidence label.

Deterministic by construction: rules for the fixed cases, retrieval with fixed tie-breaks, LLM calls at
temperature 0 with a fixed seed and a request-hash cache (llm.py). The model only words the answer; code
decides the sources, checks every number against them and computes the confidence label.

    python -m sfs_rag.answer "Bis zu welcher Länge gibt es die BS-6,1?"
"""
import json
import re
import sys
import time
from functools import lru_cache

from . import llm
from .rewrite import rewrite

PROMPT_VERSION = "ans-v2"
TOP_K = 8                 # passages given to the model
LANGS = {"DE": "German", "EN": "English", "FR": "French", "IT": "Italian"}

CONF_LABEL = {"DE": "KI Konfidenz", "EN": "AI confidence", "FR": "Confiance IA", "IT": "Confidenza IA"}
CONF_VALUE = {
    "DE": {"high": "Hoch", "medium": "Mittel", "low": "Niedrig"},
    "EN": {"high": "High", "medium": "Medium", "low": "Low"},
    "FR": {"high": "Élevée", "medium": "Moyenne", "low": "Faible"},
    "IT": {"high": "Alta", "medium": "Media", "low": "Bassa"},
}
SOURCES_LABEL = {"DE": "Quellen", "EN": "Sources", "FR": "Sources", "IT": "Fonti"}

# ---- rule-based routes (fixed answers, no LLM) ----
_PRICE_RE = re.compile(r"\b(preis\w*|kostet|price\w*|pricing|cost(s|ing)?|prix|tarif\w*|prezz\w*|costa|listino)\b", re.I)
_WIND_RE = re.compile(r"(windsog\w*|windlast\w*|wind\s*(uplift\s*)?load|charges?\s+de\s+vent|carico\s+(del\s+)?vento)", re.I)
_BUILDING_RE = re.compile(r"(geb[äa]ude|building|b[âa]timent|edificio|zone|zona|\d+\s*m\b)", re.I)

TEMPLATES = {
    "price": {
        "DE": "Preise und Preislisten sind in den technischen SFS-Unterlagen nicht enthalten. Bitte nutzen Sie den "
              "SFS Webshop oder wenden Sie sich an den SFS Verkauf / Innendienst.",
        "EN": "Prices and price lists are not part of the SFS technical documents. Please use the SFS web shop "
              "or contact SFS sales.",
        "FR": "Les prix et listes de prix ne figurent pas dans la documentation technique SFS. Veuillez consulter "
              "la boutique en ligne SFS ou contacter le service commercial SFS.",
        "IT": "Prezzi e listini non sono contenuti nella documentazione tecnica SFS. Si prega di consultare il "
              "web shop SFS o di contattare l'ufficio vendite SFS.",
    },
    "wind": {
        "DE": "Die Windsogbemessung für ein konkretes Gebäude ist nicht Teil der Produktdokumentation und kann hier "
              "nicht berechnet werden. Bitte nutzen Sie den SFS Roof Calculator bzw. den Windlast-Berechnungsservice "
              "von SFS.",
        "EN": "Wind uplift design for a specific building is not part of the product documentation and cannot be "
              "calculated here. Please use the SFS Roof Calculator or the SFS wind load calculation service.",
        "FR": "Le dimensionnement au vent d'un bâtiment donné ne fait pas partie de la documentation produit et ne "
              "peut pas être calculé ici. Veuillez utiliser le SFS Roof Calculator ou le service de calcul des "
              "charges de vent de SFS.",
        "IT": "Il dimensionamento al vento di un edificio specifico non fa parte della documentazione di prodotto e "
              "non può essere calcolato qui. Si prega di utilizzare il SFS Roof Calculator o il servizio di calcolo "
              "dei carichi del vento di SFS.",
    },
}

SYSTEM = """You are the SFS Product Knowledge Assistant for SFS flat-roof fastening systems (fasteners, sleeves, \
stress plates, tools; product families isofast, isotak, isoweld). You answer from the numbered source passages \
only. These are excerpts from SFS documents: product sheets, catalogues, declarations of performance, approvals, \
technical bulletins and training videos.

Rules:
1. Use only facts stated in the sources. Never use outside knowledge, never guess, never extrapolate a value.
2. Put the source number in square brackets after each fact, e.g. "Material number 2156413 [2]".
3. Copy product codes, material numbers, values and units exactly as written in the sources. Keep the \
sources' modality: "required", "recommended" and "not needed" are different statements.
4. Answer every part of the question the sources cover. If a part is not covered, say which part is not \
documented. Only if the sources contain nothing relevant, say that it is not documented in the SFS \
documents available to you and recommend contacting SFS technical support.
5. If the question is outside SFS fastening products (e.g. supplying insulation or membranes, building \
design calculations, other manufacturers' products), say that it is out of scope and state briefly what the \
documents cover.
6. Ask a short clarifying question instead of answering only when the question refers to a specific but \
unnamed product (e.g. "the sleeve", "our screw") and the answer depends on which one it is. If the question \
asks which or all products fit a purpose, list all that the sources name for it, with codes.
7. Do not state that a product is suitable for a substrate, membrane or application unless a source says so.
8. Answer in {language}. Be short and precise: 1 to 5 sentences, or a short list.
9. End with one line containing exactly one of: TYPE: answer | TYPE: not_documented | TYPE: out_of_scope | \
TYPE: clarify"""

_TYPE_RE = re.compile(r"\bTYPE:\s*(answer|not_documented|out_of_scope|clarify)\b\.?", re.I)
_CITE_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_NUM_RE = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*(?![\w])")


@lru_cache(maxsize=1)
def _question_detector():
    from lingua import Language, LanguageDetectorBuilder

    return LanguageDetectorBuilder.from_languages(Language.GERMAN, Language.ENGLISH, Language.FRENCH,
                                                  Language.ITALIAN).build()


def language_of(question: str) -> str:
    """DE/EN/FR/IT only (questions come in these four), so short questions are detected reliably."""
    lang = _question_detector().detect_language_of(question)
    return {"GERMAN": "DE", "ENGLISH": "EN", "FRENCH": "FR", "ITALIAN": "IT"}.get(lang.name, "EN") if lang else "EN"


def route(question: str) -> str | None:
    """Fixed routes decided by rules (no LLM): 'price', 'wind', or None."""
    if _PRICE_RE.search(question):
        return "price"
    if _WIND_RE.search(question) and _BUILDING_RE.search(question):
        return "wind"
    return None


def _norm_num(n: str) -> str:
    """'1.500' / '1,500' / '1500' -> '1500'; '6,1' -> '6.1' (thousands vs decimal by group length)."""
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", n):
        return re.sub(r"[.,]", "", n)
    return n.replace(",", ".")


def _numbers(text: str) -> set[str]:
    t = text.replace("×", "x")
    t = _CITE_RE.sub(" ", t)
    return {_norm_num(m) for m in _NUM_RE.findall(t)}


def group_pages(hits, k=TOP_K, max_chars=3500):
    """Merge retrieved chunks of the same document page into one passage (in rank order), keep k pages.

    The model then sees k distinct pages instead of several chunks of one page, and citations are per page,
    the way SFS cites. Structured rows (product variants, materials, tests) keep their own entries.
    """
    pages, order = {}, []
    for h in hits:
        key = (h["file_path"], h["page"], h["kind"] if h["kind"] in ("product_variant", "product_material",
                                                                      "pull_through_test") else "page")
        if key not in pages:
            if len(order) == k:
                continue
            pages[key] = dict(h, text=h["text"].strip())
            order.append(key)
        elif len(pages[key]["text"]) < max_chars and h["text"].strip() not in pages[key]["text"]:
            p = pages[key]
            p["text"] = (p["text"] + "\n…\n" + h["text"].strip())[:max_chars]
            p["trust"] = "ocr" if "ocr" in (p["trust"], h["trust"]) else p["trust"]
            p["superseded"] = p["superseded"] or h["superseded"]
    return [pages[key] for key in order]


def _context(hits):
    blocks = []
    for n, h in enumerate(hits, 1):
        blocks.append(f"[{n}] {h['citation']}\n{h['text'].strip()}")
    return "\n\n".join(blocks)


def _confidence(kind, ruled, cited, unsupported):
    if kind in ("not_documented", "out_of_scope"):
        return "high" if ruled else "medium"
    if kind == "clarify":
        return "medium"
    if not cited or unsupported:
        return "low"
    if any(h["trust"] == "ocr" or h["superseded"] for h in cited):
        return "medium"
    return "high"


def _finish(question, lang, kind, body, cited, unsupported, conf, timings, route_name, hits):
    lines = [body.strip()]
    if cited:
        lines.append(f"{SOURCES_LABEL[lang]}: " + "; ".join(h["citation"] for h in cited))
    lines.append(f"{CONF_LABEL[lang]}: {CONF_VALUE[lang][conf]}")
    return {
        "question": question, "language": lang, "type": kind, "route": route_name,
        "answer": "\n\n".join(lines), "confidence": conf,
        "sources": [{"citation": h["citation"], "file": h["file_path"], "page": h["page"]} for h in cited],
        "unsupported_numbers": sorted(unsupported),
        "retrieved": [h["citation"] for h in hits],
        "model": llm.MODEL, "prompt_version": PROMPT_VERSION, "timings_s": timings,
    }


def default_retriever():
    """Local Retriever on a GPU machine; otherwise the retrieval server started by jobs/serve_cineca.sbatch."""
    import torch

    if torch.cuda.is_available():
        from .retrieve import Retriever

        return Retriever()
    from .server import INFO_FILE, RemoteRetriever

    if not INFO_FILE.exists():
        raise RuntimeError("no GPU here and no retrieval server: start one with jobs/serve_cineca.sbatch")
    R = RemoteRetriever()
    R.health()
    return R


class Assistant:
    def __init__(self, retriever=None, rerank=False):
        if retriever is None:
            retriever = default_retriever()
        self.R = retriever
        self.rerank = rerank
        language_of("Bis zu welcher Länge gibt es die BS-6,1?")  # loads the language detector (~10 s) once

    def answer(self, question: str) -> dict:
        t0 = time.time()
        timings = {}
        lang = language_of(question)
        r = route(question)
        if r:
            timings["total"] = round(time.time() - t0, 3)
            return _finish(question, lang, "not_documented" if r == "price" else "out_of_scope",
                           TEMPLATES[r][lang], [], set(), "high", timings, r, [])

        t = time.time()
        rw = rewrite(question)
        timings["rewrite"] = round(time.time() - t, 3)
        t = time.time()
        hits = group_pages(self.R.search(question, k=3 * TOP_K, rewrites=rw, rerank=self.rerank))
        timings["retrieve"] = round(time.time() - t, 3)

        t = time.time()
        msgs = [{"role": "system", "content": SYSTEM.format(language=LANGS[lang])},
                {"role": "user", "content": f"Question: {question}\n\nSources:\n\n{_context(hits)}"}]
        reply = llm.chat(msgs, model=llm.MODEL, max_tokens=600)
        timings["generate"] = round(time.time() - t, 3)

        tags = _TYPE_RE.findall(reply)
        kind = tags[-1].lower() if tags else "answer"
        body = _TYPE_RE.sub("", reply).strip()
        nums = sorted({int(x) for g in _CITE_RE.findall(body) for x in g.split(",") if x.strip().isdigit()})
        cited = [hits[n - 1] for n in nums if 1 <= n <= len(hits)]
        unsupported = set()
        if kind == "answer":
            allowed = _numbers(question) | set().union(*[_numbers(h["text"] + " " + h["citation"]) for h in cited]) \
                if cited else _numbers(question)
            unsupported = {n for n in _numbers(body) if n not in allowed}
        conf = _confidence(kind, False, cited, unsupported)
        timings["total"] = round(time.time() - t0, 3)
        return _finish(question, lang, kind, body, cited, unsupported, conf, timings, None, hits)


def main():
    q = " ".join(sys.argv[1:]) or "Bis zu welcher Länge gibt es die BS-6,1 und welche Materialnummer hat die 300 mm?"
    a = Assistant().answer(q)
    print(a["answer"])
    print(json.dumps({k: v for k, v in a.items() if k != "answer"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
