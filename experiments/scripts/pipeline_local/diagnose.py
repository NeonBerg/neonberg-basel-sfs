"""Why does a corpus miss a gold page? Per question (ids, counts and ranks only):
gold-page records, how many are truncated (>1024 tokens), best dense/BM25 rank of any gold-page record in the FULL list,
exact-lookup: products found in the query, size of their product lists, and where variant records fall in the
id-ordered list that Retriever.exact() truncates to k*4=200 before prioritising variants.
  python diagnose.py <artifact dir>       (env as for retrieval)"""
import json
import os
import sys

os.environ["SFS_LLM_OFFLINE"] = "1"


def main():
    from sfs_rag.eval_retrieval import load_questions
    from sfs_rag.retrieve import Retriever
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained("Qwen/Qwen3-Embedding-0.6B")
    R = Retriever(load_dense=True)
    ntok = [len(x) for x in tok([r["embed_text"] for r in R.recs])["input_ids"]]
    for qid, q, g in load_questions():
        if not g["gold"]:
            continue
        gold = [i for i, r in enumerate(R.recs) if any(x["file"] in r["file_path"] and x["page"] == r["page"] for x in g["gold"])]
        d, _ = R.dense(q, k=len(R.recs))
        s, _ = R.sparse(q, k=len(R.recs))
        dr = min((d.index(i) + 1 for i in gold), default=None)
        sr = min((s.index(i) + 1 for i in gold if i in s), default=None)
        prods = R.products_in(q)
        sizes = [len(R.by_product.get(p, [])) for p in prods]
        var_pos = [[k for k, i in enumerate(R.by_product.get(p, [])) if R.recs[i]["kind"] == "product_variant"][:1] for p in prods]
        gold_in_prod = [sum(1 for i in R.by_product.get(p, []) if i in set(gold)) for p in prods]
        print(f"{qid:7s} gold recs {len(gold):3d} (truncated {sum(ntok[i] > 1024 for i in gold)}, kinds "
              f"{sorted({R.recs[i]['kind'] for i in gold})}) | best dense {dr} bm25 {sr} | query products {len(prods)} "
              f"list sizes {sizes} first-variant index {var_pos} gold-in-list {gold_in_prod}")


if __name__ == "__main__":
    sys.exit(main())
