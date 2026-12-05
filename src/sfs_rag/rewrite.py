"""Query rewrite with Apertus: translate the question to EN and DE and add search terms.

Most product sheets are English, the catalogue exists in DE/FR/IT, and users ask in DE/EN/FR/IT, often
with words that differ from the document wording (e.g. 'painted' vs a coating name). The rewrite gives
retrieval extra query variants; the original question is always searched too, so a bad rewrite can
only add candidates, never remove them. Deterministic: temperature 0, fixed seed, cached (see llm.py).

    python -m sfs_rag.rewrite                 # precompute rewrites for the 20 dev questions (login node)
    python -m sfs_rag.rewrite "Frage ..."     # rewrite one question and print it
"""
import json
import re
import sys

from . import llm

PROMPT_VERSION = "rw-v2"
SYSTEM = """You prepare search queries for a document search over SFS flat-roof fastening documentation \
(product sheets, catalogues, declarations of performance, approvals, technical bulletins, installation videos).

Background on the product families:
- isofast: seam fastening system, full metallic (fastener + metal stress plate).
- isotak: seam fastening system with plastic sleeves (sleeve, or sleeve + stress plate).
- isoweld: field fastening system by induction welding of the membrane onto stress plates.
- Product codes look like BS-6,1 or BS-6.1, TIA-T25-6,3x90, RP50n, FI-R-20n; material numbers have 7 digits.

Rewrite the user's question for the search. Reply with one JSON object only, no other text:
{"en": "<the question in English>", "de": "<the question in German>", \
"terms": ["<up to 6 short search terms: technical synonyms, the document wording a manufacturer would \
use, related product family>"]}

Rules: keep every product code, number and unit exactly as written. Do not answer the question. \
Do not invent product codes or material numbers. Name a product family only if the question is about it."""


def _parse(reply: str) -> dict:
    m = re.search(r"\{.*\}", reply, re.S)
    if not m:
        return {}
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}
    out = {}
    for lang in ("en", "de"):
        if isinstance(d.get(lang), str) and d[lang].strip():
            out[lang] = d[lang].strip()
    terms = d.get("terms")
    if isinstance(terms, list):
        out["terms"] = [t.strip() for t in terms if isinstance(t, str) and t.strip()][:6]
    return out


def rewrite(question: str, model: str | None = None) -> dict:
    """Return {'en': ..., 'de': ..., 'terms': [...]} (keys missing if the reply could not be parsed)."""
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    return _parse(llm.chat(msgs, model=model or llm.MODEL_FAST, max_tokens=300))


def variants(question: str, rw: dict) -> list[str]:
    """Extra query strings from a rewrite, without duplicates of the original question."""
    out = []
    for v in (rw.get("en"), rw.get("de"), " ".join(rw.get("terms", []))):
        if v and v.strip().lower() != question.strip().lower() and v not in out:
            out.append(v)
    return out


def main():
    import time

    from .eval_retrieval import load_questions

    if len(sys.argv) > 1 and not sys.argv[1].startswith("--"):
        print(json.dumps(rewrite(" ".join(sys.argv[1:])), ensure_ascii=False, indent=1))
        return
    for model in (llm.MODEL_FAST, llm.MODEL_PLAIN):
        lat = []
        for qid, q, _ in load_questions():
            t = time.time()
            rw = rewrite(q, model=model)
            lat.append(time.time() - t)
            print(f"[{model}] {qid}: {json.dumps(rw, ensure_ascii=False)[:220]}")
        lat.sort()
        print(f"[{model}] latency p50={lat[len(lat)//2]:.2f}s max={lat[-1]:.2f}s (0 s = cached)\n")


if __name__ == "__main__":
    main()
