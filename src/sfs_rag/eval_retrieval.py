"""Retrieval evaluation on the 20 development questions (training 10 + extra 10).

A question counts as a hit@k when any gold (file, page) appears in the top-k results.
Reports dense-only, BM25-only, exact-only and the fused hybrid ranking. The test set is never touched.

    python -m sfs_rag.eval_retrieval
"""
import json
import time

from . import config
from .retrieve import Retriever

KS = (1, 3, 5, 10)


def load_questions():
    qs = {}
    for f in ("SFS_training_set_10.jsonl", "SFS_extra_training_set_10.jsonl"):
        for line in open(config.REPO / "practice_set" / f, encoding="utf-8"):
            r = json.loads(line)
            qs[r["ID"]] = r["Question"]
    gold = json.load(open(config.REPO / "eval" / "dev_gold.json"))["questions"]
    return [(g["id"], qs[g["id"]], g) for g in gold]


def first_hit(recs, gold):
    for rank, r in enumerate(recs, 1):
        if any(g["file"] in r["file_path"] and g["page"] == r["page"] for g in gold):
            return rank
    return None


def main():
    t0 = time.time()
    R = Retriever()
    print(f"retriever ready in {time.time() - t0:.1f}s on {R.device}, {len(R.recs)} records")
    rows, lat = [], []
    for qid, q, g in load_questions():
        if not g["gold"]:
            continue
        t = time.time()
        hits, parts = R.search(q, k=10, return_parts=True)
        lat.append(time.time() - t)
        ranks = {"hybrid": first_hit(hits, g["gold"])}
        for name, idx in parts.items():
            ranks[name] = first_hit([R.recs[i] for i in idx[:10]], g["gold"])
        rows.append((qid, q, ranks, hits[0]["citation"]))

    names = ["hybrid", "dense", "bm25", "exact"]
    print(f"\n{'id':8} " + " ".join(f"{n:>7}" for n in names) + "  top-1 result")
    for qid, q, ranks, top in rows:
        print(f"{qid:8} " + " ".join(f"{(ranks.get(n) or '-'):>7}" for n in names) + f"  {top[:70]}")
    print(f"\nquestions with gold pages: {len(rows)}")
    summary = {}
    for n in names:
        summary[n] = {f"hit@{k}": sum(1 for row in rows if (row[2].get(n) or 99) <= k) for k in KS}
        mrr = sum(1 / r[2][n] for r in rows if r[2].get(n)) / len(rows)
        summary[n]["MRR"] = round(mrr, 3)
        print(f"{n:7} " + "  ".join(f"hit@{k}={summary[n][f'hit@{k}']:2}/{len(rows)}" for k in KS) + f"  MRR={mrr:.3f}")
    lat.sort()
    print(f"search latency p50={lat[len(lat)//2]*1000:.0f} ms  max={lat[-1]*1000:.0f} ms")
    out = config.ARTIFACTS / "eval_retrieval.json"
    json.dump({"summary": summary, "per_question": [{"id": a, "ranks": c, "top1": d} for a, b, c, d in rows]},
              open(out, "w"), indent=1)
    print("saved", out)


if __name__ == "__main__":
    main()
