"""Citation correctness of top-5 hits, checked against OUR independent page text (all chunks of that PDF page in the
8af5279 corpus, any status): a hit's citation is 'supported' when >= 60% of its distinct word tokens (len >= 3, or numbers)
occur on the cited physical page. Office hits (page None) are counted separately. Also: gold-source consistency.
Counts only.   python citations.py <corpus dir> <name>=<artifact dir> ..."""
import collections
import glob
import json
import os
import re
import sys
from pathlib import Path

V = Path(sys.argv[1])
TOK = re.compile(r"[a-zäöüßàâçéèêëîïôûùœ]{3,}|\d+(?:[.,]\d+)?")


def toks(s):
    return {t.replace(",", ".") for t in TOK.findall((s or "").lower())}


page_tokens = collections.defaultdict(set)
for f in sorted(glob.glob(str(V / "chunks.part-*.jsonl"))):
    for line in open(f, encoding="utf-8").read().split("\n"):
        if line.strip():
            c = json.loads(line)
            if c["locator"].get("kind") == "pdf_page":
                page_tokens[(c["doc_id"], c["page"])] |= toks(c["text"])
man = [json.loads(l) for l in open(V / "manifest.jsonl", encoding="utf-8")]

for arg in sys.argv[2:]:
    name, d = arg.split("=", 1)
    d = Path(d)
    recs = {}
    for line in open(d / "records.jsonl", encoding="utf-8"):
        r = json.loads(line)
        recs[r["id"]] = r
    E = json.load(open(d / "smoke_eval.json" if (d / "smoke_eval.json").exists() else d / "eval_full.json"))
    st = collections.Counter()
    for row in E["rows"]:
        for h in row["top10"][:5]:
            r = recs[h["id"]]
            if r["page"] is None:
                st["office_hits"] += 1
                continue
            st["pdf_hits"] += 1
            pt = page_tokens.get((r["doc_id"], r["page"]))
            if pt is None:
                st["page_not_in_our_corpus"] += 1
                continue
            t = toks(r["text"])
            share = len(t & pt) / max(1, len(t))
            st["supported"] += share >= 0.6
            st["weak"] += 0.3 <= share < 0.6
            st["unsupported"] += share < 0.3
    pdf = st["pdf_hits"] - st["page_not_in_our_corpus"]
    print(f"{name:14s} top-5 hits: {dict(st)} | supported {st['supported'] / max(1, pdf):.1%} of checkable PDF hits")

# gold sources: does the gold file resolve to the record file_path of each corpus (representative vs duplicate copy)?
gold = json.load(open(Path(os.environ["SFS_PIPELINE_REPO"]) / "eval" / "dev_gold.json", encoding="utf-8"))["questions"]
st = collections.Counter()
for q in gold:
    for g in q["gold"]:
        st["gold_refs"] += 1
        rep = [m for m in man if g["file"] in m["file_path"]]
        dup = [m for m in man if not rep and any(g["file"] in x for x in m["file_paths"])]
        st["file_is_our_representative_path"] += bool(rep)
        st["file_only_as_duplicate_copy_in_ours"] += bool(dup)
        st["file_missing_in_ours"] += not rep and not dup
        for m in rep or dup:
            st["page_beyond_doc_length"] += g["page"] > (m.get("pages") or 0)
            st["gold_page_has_our_text"] += (m["doc_id"], g["page"]) in page_tokens
            break
print("gold sources vs our corpus:", dict(st))
