"""Local retrieval smoke test for feature/pipeline without any LLM call: reuses sfs_rag.eval_retrieval's question
loading, scoring and summary, but runs only the 'hybrid' setup (no rewrites, no reranker).
Prints question ids, gold ranks and aggregate scores only (no document titles or text).

  set PYTHONPATH=<worktree>\\src ; SFS_ARTIFACTS=<dir> ; python smoke_eval.py [--dense] [--out name]
"""
import argparse
import json
import os
import sys
import time

os.environ["SFS_LLM_OFFLINE"] = "1"                     # a cache miss raises instead of calling the gateway
for k in ("LLM_API_KEY", "APERTUS_API_KEY"):
    os.environ.pop(k, None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dense", action="store_true")
    ap.add_argument("--out", default="smoke_eval.json")
    ap.add_argument("--exact-fix", action="store_true")
    a = ap.parse_args()
    from sfs_rag import config
    from sfs_rag.eval_retrieval import load_questions, run_config, summarize
    from sfs_rag.retrieve import MATNO_RE, Retriever
    if a.exact_fix:
        def exact_fixed(self, query, k=50):
            hits = []
            for m in MATNO_RE.findall(query):
                hits += self.by_matno.get(m, [])
            for p in self.products_in(query):
                hits += self.by_product.get(p, [])            # no pre-cut
            seen, out = set(), []
            for i in hits:
                if i not in seen:
                    seen.add(i)
                    out.append(i)
            out.sort(key=lambda i: (self.recs[i]["kind"] != "product_variant",
                                    self.recs[i]["category"] not in ("product_sheets", "catalogues")))
            return out[:k]
        Retriever.exact = exact_fixed
    t0 = time.time()
    R = Retriever(load_dense=a.dense)
    print(f"retriever ready in {time.time() - t0:.1f}s on {R.device}, {len(R.recs)} records, dense={a.dense}, exact_fix={a.exact_fix}")
    qs = [(qid, q, g) for qid, q, g in load_questions() if g["gold"]]
    rows, lat = run_config(R, qs, None, False)
    s = summarize(rows)
    s["p50_ms"], s["max_ms"] = round(lat[len(lat) // 2] * 1000), round(lat[-1] * 1000)
    methods = ["dense", "bm25", "exact"] if a.dense else ["bm25", "exact"]
    print(f"{'id':8} {'fused':>6} " + " ".join(f"{m:>6}" for m in methods) + " facts@5")
    for r in rows:
        print(f"{r['id']:8} {(r['rank'] or '-'):>6} " + " ".join(f"{(r['parts'].get(m) or '-'):>6}" for m in methods)
              + f" {r['facts5']}")
    print(json.dumps(s))
    for (qid, q, g), r in zip(qs, rows):
        r.pop("top1", None)                              # keep the saved file free of document titles
        r["top10"] = [{"id": h["id"], "doc_id": h["doc_id"], "file_path": h["file_path"], "page": h["page"],
                       "trust": h["trust"], "kind": h["kind"]} for h in R.search(q, k=10)]
        r["gold"] = g["gold"]
    from pathlib import Path
    out = Path(a.out) if os.path.isabs(a.out) else config.ARTIFACTS / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"summary": s, "rows": rows, "exact_fix": a.exact_fix, "artifacts": str(config.ARTIFACTS)}, open(out, "w"), indent=1)


if __name__ == "__main__":
    sys.exit(main())
