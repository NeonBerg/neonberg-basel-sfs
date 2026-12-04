"""Diagnose retrieval misses: extraction quality vs ranking.

For each dev question with gold pages:
  facts_on_gold : do the gold-page records contain the key facts (normalised substring match)?
  deep ranks    : rank of first gold record in the full dense / BM25 ranking and in a deep hybrid list
  ans@5         : does any hybrid top-5 record contain all key facts (gold page or not)?
"""
import json
import sys

import torch

from . import config
from .eval_retrieval import FACTS, has_facts, load_questions
from .retrieve import Retriever

def is_gold(r, gold):
    return any(g["file"] in r["file_path"] and g["page"] == r["page"] for g in gold)


def first_rank(idx_list, recs, gold):
    for rank, i in enumerate(idx_list, 1):
        if is_gold(recs[i], gold):
            return rank
    return None


def main():
    device = sys.argv[1] if len(sys.argv) > 1 else ("cuda" if torch.cuda.is_available() else "cpu")
    R = Retriever(device=device)
    recs = R.recs
    N = len(recs)
    rows = []
    for qid, q, g in load_questions():
        gold = g["gold"]
        if not gold:
            continue
        facts = FACTS.get(qid)
        gold_recs = [r for r in recs if is_gold(r, gold)]
        page_text = " ".join(r["text"] for r in gold_recs)
        facts_on_gold = has_facts(page_text, facts) if facts else None
        d, _ = R.dense(q, k=N)
        s, _ = R.sparse(q, k=1000)
        hy = R.search(q, k=300)
        hy_rank = next((k for k, h in enumerate(hy, 1) if is_gold(h, gold)), None)
        top5 = R.search(q, k=5)
        ans5 = any(has_facts(h["text"], facts) for h in top5) if facts else None
        rows.append(dict(id=qid, expect=g["expect"], facts_on_gold=facts_on_gold,
                         dense=first_rank(d, recs, gold), bm25=first_rank(s, recs, gold),
                         hybrid=hy_rank, ans5=ans5,
                         top5=[h["citation"][:55] for h in top5]))
    print(f"\n{'id':7} {'expect':9} {'facts_on_gold':13} {'dense':>6} {'bm25':>6} {'hybrid':>6}  ans@5")
    for r in rows:
        f = lambda v: "-" if v is None else str(v)
        print(f"{r['id']:7} {r['expect']:9} {f(r['facts_on_gold']):13} {f(r['dense']):>6} {f(r['bm25']):>6} "
              f"{f(r['hybrid']):>6}  {f(r['ans5'])}")
    for cut in (5, 10, 20, 50, 100):
        print(f"gold within top-{cut:<3}: dense {sum(1 for r in rows if r['dense'] and r['dense'] <= cut)}/{len(rows)}"
              f"  hybrid {sum(1 for r in rows if r['hybrid'] and r['hybrid'] <= cut)}/{len(rows)}")
    json.dump(rows, open(config.ARTIFACTS / "diag_retrieval.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
