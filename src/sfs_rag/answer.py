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
from collections import defaultdict
from functools import lru_cache

from . import config, llm
from .rewrite import rewrite

PROMPT_VERSION = "ans-v4"
STRUCTURED_KINDS = {"product_variant", "product_material", "pull_through_test", "table_row", "pdf_table",
                    "material_list"}
CANDIDATES = 60           # ranked records fetched before grouping them into TOP_K pages / tables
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
documented. If the asked fact is not stated but the sources give closely related facts (e.g. asked about \
painted fasteners, the sources name the available coatings), say that the point is not documented, give the \
related facts, and use TYPE: answer. Only if the sources contain nothing relevant, say that it is not \
documented in the SFS documents available to you and recommend contacting SFS technical support.
5. If the question is outside SFS fastening products (e.g. supplying insulation or membranes, building \
design calculations, other manufacturers' products), say that it is out of scope and state briefly what the \
documents cover.
6. If the question refers to a specific but unnamed product (e.g. "the sleeve", "our screw", "this plate") \
and the answer depends on which one it is, ask a short clarifying question for the missing product code(s) \
instead of answering, and end with TYPE: clarify. This applies even when the sources contain nothing \
relevant (rule 4 does not apply then). If the question asks which or all products fit a purpose, list all that the sources name for it, with \
codes.
7. Do not state that a product is suitable for a substrate, membrane or application unless a source says so. \
If the question asks about a product on a substrate or application that the sources do not list for it, say \
so and name the substrates or applications the sources do list for that product.
8. When you name a specific product variant (code with dimensions, e.g. BS-6,1×300), also give its material \
number and packing unit if the sources state them. For a combination or selection table, give the matching \
row (all its values), not neighbouring rows.
9. Sources marked "OLDER DOCUMENT" are superseded. If one conflicts with a current source (product sheet, \
System Overview, 2025 catalogue, current ETA), follow the current source and do not repeat the older claim. \
Use an older document only for a point no current source covers, and say that it comes from an older document.
10. Answer in {language}. Be short and precise: 1 to 5 sentences, or a short list.
11. End with one line containing exactly one of: TYPE: answer | TYPE: not_documented | TYPE: out_of_scope | \
TYPE: clarify"""

REASONING_FORMAT = """

Output format (follow it exactly):
REASONING:
<think step by step: which sources answer the question, which product variant or table row matches, whether \
the question names the product precisely enough, whether a value is really stated or would have to be guessed. \
At most 10 short lines.>
ANSWER:
<the final answer for the user, in {language} only, following rules 1-10, with [n] citations; no reasoning here>
TYPE: answer | not_documented | out_of_scope | clarify (exactly one)"""

MAX_REASONING_CHARS = 8000  # the format asks for <= 10 short lines (median reply ~1,000 chars); 4000 tokens ~ 15k chars
_LEAK_RE = re.compile(r"step[- ]by[- ]step|^\s*\**\s*REASONING\b|\bThe question asks\b", re.I | re.M)
_ANSWER_RE = re.compile(r"^\s*\**\s*(?:FINAL\s+)?ANSWER\s*(?:\([^)]*\))?\s*\**\s*:\s*\**", re.I | re.M)


def split_reasoning(reply: str) -> tuple[str, str]:
    """(reasoning, answer) of a REASONING/ANSWER reply. Without the ANSWER marker: the text after the last
    TYPE tag if there is any (the model sometimes tags before answering), else the whole reply."""
    m = list(_ANSWER_RE.finditer(reply))
    if m:
        reasoning = reply[:m[-1].start()]
        return re.sub(r"^\s*\**\s*REASONING\s*\**\s*:\s*", "", reasoning, flags=re.I).strip(), reply[m[-1].end():]
    t = list(_TYPE_RE.finditer(reply))
    if t and reply[t[-1].end():].strip():
        return reply[:t[-1].start()].strip(), reply[t[-1].end():]
    return "", reply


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


@lru_cache(maxsize=1)
def _pages() -> dict:
    """(file_path, page) -> chunk texts of that page in reading order (artifacts/pages.jsonl, see build_records)."""
    out = {}
    if config.PAGES.is_file():
        for line in open(config.PAGES, encoding="utf-8"):
            p = json.loads(line)
            out[(p["file_path"], p["page"])] = p["parts"]
    return out


@lru_cache(maxsize=1)
def _tables() -> dict:
    """table_id -> full table text (artifacts/table_text.jsonl, see build_records.table_records)."""
    out = {}
    if config.TABLE_TEXT.is_file():
        for line in open(config.TABLE_TEXT, encoding="utf-8"):
            t = json.loads(line)
            out[t["table_id"]] = t["text"]
    return out


TABLE_KINDS = {"table_row", "pdf_table", "table_list"}


def _complete_page(file_path, page, retrieved_parts, max_chars):
    """Whole page text when it fits, else the retrieved chunks with their neighbours; None to keep the hits.

    A retrieved chunk often holds only part of a section (e.g. the rpm values but not the drill power that
    follows on the same page), so the model gets the surrounding text of the page too.
    """
    parts = _pages().get((file_path, page))
    if not parts or not retrieved_parts:
        return None
    full = "\n".join(p["text"] for p in parts)
    if len(full) <= max_chars:
        return full
    want = {n + d for n in retrieved_parts for d in (-1, 0, 1)}
    text = "\n…\n".join(p["text"] for p in parts if p["part"] in want)
    return text if len(text) <= max_chars else None


def group_pages(hits, k=TOP_K, max_chars=4000, table_chars=6000):
    """Merge retrieved chunks of the same document page into one passage (in rank order), keep k pages.

    The model then sees k distinct pages instead of several chunks of one page, and citations are per page,
    the way SFS cites. Each page passage is then completed from the page store (_complete_page). Hits from a
    rebuilt PDF table are grouped per table and replaced by the whole table when it fits. Structured rows
    (product variants, materials, tests, material lists) keep their own entries.
    """
    pages, order, parts = {}, [], defaultdict(set)
    for h in hits:
        if h["kind"] in TABLE_KINDS and h.get("table_id"):
            key = (h["file_path"], h["page"], "table:" + h["table_id"])
        else:
            key = (h["file_path"], h["page"], h["kind"] if h["kind"] in STRUCTURED_KINDS else "page")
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
        if key[2] == "page" and h.get("part") is not None and h["src"] == "sid":
            parts[key].add(h["part"])
    for key in order:
        if key[2] == "page":
            text = _complete_page(key[0], key[1], parts[key], max_chars)
            if text:
                pages[key]["text"] = text
        elif key[2].startswith("table:"):  # a row of a table was retrieved: show the whole table if it fits
            text = _tables().get(key[2][6:])
            if text and len(text) <= table_chars:
                pages[key]["text"] = "Table:\n" + text
    return [pages[key] for key in order]


def _context(hits):
    blocks = []
    for n, h in enumerate(hits, 1):
        old = " (OLDER DOCUMENT, superseded by a newer version)" if h.get("superseded") else ""
        blocks.append(f"[{n}] {h['citation']}{old}\n{h['text'].strip()}")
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
        "answer": "\n\n".join(lines), "body": body.strip(), "confidence": conf,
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
    def __init__(self, retriever=None, rerank=True):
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
        hits = group_pages(self.R.search(question, k=CANDIDATES, rewrites=rw, rerank=self.rerank))
        timings["retrieve"] = round(time.time() - t, 3)

        t = time.time()
        system = SYSTEM.format(language=LANGS[lang])
        thinking = "thinking" in llm.MODEL
        if thinking:  # the reasoning model only reasons when told to; the format keeps reasoning out of the answer
            system += REASONING_FORMAT.format(language=LANGS[lang])
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": f"Question: {question}\n\nSources:\n\n{_context(hits)}"}]
        # reasoning models spend most tokens on the (stripped) reasoning
        reply = llm.chat(msgs, model=llm.MODEL, max_tokens=4000 if "thinking" in llm.MODEL else 600)
        timings["generate"] = round(time.time() - t, 3)

        reasoning = ""
        if thinking:
            raw_len = len(reply)
            reasoning, reply = split_reasoning(reply)
            if (not _TYPE_RE.sub("", reply).strip() or raw_len > MAX_REASONING_CHARS
                    or _LEAK_RE.search(reply)):
                # reasoning ran out of tokens (a runaway reply can contain a stray "Answer:" line) or leaked into
                # the answer: answer without reasoning (frozen prompt)
                t = time.time()
                msgs[0]["content"] = SYSTEM.format(language=LANGS[lang])
                reply = llm.chat(msgs, model=llm.MODEL_PLAIN, max_tokens=600)
                timings["fallback"] = round(time.time() - t, 3)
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
        out = _finish(question, lang, kind, body, cited, unsupported, conf, timings, None, hits)
        if thinking:
            out["reasoning"] = reasoning
        return out


def main():
    q = " ".join(sys.argv[1:]) or "Bis zu welcher Länge gibt es die BS-6,1 und welche Materialnummer hat die 300 mm?"
    a = Assistant().answer(q)
    print(a["answer"])
    print(json.dumps({k: v for k, v in a.items() if k != "answer"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
