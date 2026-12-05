"""Cross-language retrieval check: does a question in DE/EN/FR/IT find its source equally well?

Two question sets, both from Sid's branch feat/sfs-corpus-pipeline (copied to artifacts/sid_practice/):
  A  generated : the augmented train+test items with Expected result "Answer" and evidence chunk IDs.
                 Gold = the record(s) holding those evidence chunks (our records are 's:<chunk id>';
                 a chunk merged away by de-duplication is matched by identical text), plus list records
                 built from them (derived_from, e.g. the material lists).
  B  official  : the 10 official training questions plus Sid's hand translations into the other three
                 languages, gold pages from eval/dev_gold.json. The official test set is never touched.

Reports hit@k and MRR per question language, for the fused hybrid list and for the dense and BM25 lists
of the original question alone (dense = the multilingual embedder, BM25 = keywords, language-bound).

    python -m sfs_rag.eval_multilingual --rewrites   # login node: precompute 8B rewrites into the LLM cache
    python -m sfs_rag.eval_multilingual              # GPU node (SFS_LLM_OFFLINE=1)
"""
import json
import sys
import time
from collections import defaultdict

from . import config

SID = config.ARTIFACTS / "sid_practice"
KS = (1, 3, 5, 10)
LANGS = ("DE", "EN", "FR", "IT")


def jl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def norm_text(s):
    return " ".join((s or "").split())


def load_sets():
    gen = []
    for split in ("train", "test"):
        for r in jl(SID / f"SFS_augmented_{split}.jsonl"):
            if r["Expected result"] == "Answer" and r["Evidence chunk IDs"]:
                gen.append(dict(id=r["ID"], q=r["Question"], lang=r["Language"], template=r["Template"],
                                chunks=r["Evidence chunk IDs"]))
    gold = {g["id"]: g["gold"] for g in json.load(open(config.REPO / "eval" / "dev_gold.json"))["questions"]}
    off = []
    for r in jl(config.REPO / "practice_set" / "SFS_training_set_10.jsonl"):
        if gold.get(r["ID"]):
            off.append(dict(id=r["ID"], q=r["Question"], lang=r["Language"], template="original", gold=gold[r["ID"]]))
    for r in jl(SID / "practice_translations.jsonl"):
        if gold.get(r["Translation of"]):
            off.append(dict(id=f"{r['Translation of']}-{r['Language']}", q=r["Question"], lang=r["Language"],
                            template="translation", gold=gold[r["Translation of"]]))
    return gen, off


def gold_records(gen, recs):
    """Evidence chunk id -> set of record indexes holding it (by id, else by identical text)."""
    by_id = {r["id"]: i for i, r in enumerate(recs)}
    by_text = defaultdict(set)
    for i, r in enumerate(recs):
        by_text[norm_text(r["text"])].add(i)
    chunk_text = {}
    need = {c for g in gen for c in g["chunks"]}
    for line in open(config.SID_CORPUS / "chunks.jsonl", encoding="utf-8"):
        c = json.loads(line)
        if c["id"] in need:
            chunk_text[c["id"]] = norm_text(c["text"])
    derived = defaultdict(set)  # list records built from these chunks (build_records: derived_from)
    for i, r in enumerate(recs):
        for c in r.get("derived_from") or []:
            derived[c].add(i)
    out, unmatched = {}, 0
    for c in need:
        s = {by_id[f"s:{c}"]} if f"s:{c}" in by_id else by_text.get(chunk_text.get(c), set())
        s = s | derived[c]
        unmatched += not s
        out[c] = s
    return out, unmatched


def rank_of(idx_list, is_gold):
    for rank, i in enumerate(idx_list, 1):
        if is_gold(i):
            return rank
    return None


def summarize(rows, key):
    n = len(rows)
    if not n:
        return {}
    out = {f"hit@{k}": round(sum((r[key] or 99) <= k for r in rows) / n, 3) for k in KS}
    out["MRR"] = round(sum(1 / r[key] for r in rows if r[key]) / n, 3)
    out["n"] = n
    return out


def precompute_rewrites():
    from . import llm
    from .rewrite import rewrite

    gen, off = load_sets()
    t = time.time()
    for n, q in enumerate(gen + off, 1):
        rewrite(q["q"], model=llm.MODEL_FAST)
        if n % 25 == 0:
            print(f"{n}/{len(gen) + len(off)} rewrites, {time.time() - t:.0f}s", flush=True)
    print("done", len(gen) + len(off))


def main():
    if "--rewrites" in sys.argv:
        return precompute_rewrites()
    from . import llm
    from .retrieve import Retriever
    from .rewrite import rewrite

    gen, off = load_sets()
    R = Retriever()
    idx_of = {r["id"]: i for i, r in enumerate(R.recs)}
    gmap, unmatched = gold_records(gen, R.recs)
    print(f"{len(R.recs)} records; set A {len(gen)} questions ({unmatched} evidence chunks not in index), "
          f"set B {len(off)} questions")
    configs = [("hybrid", False, False), ("+rw-8b", True, False), ("+rw-8b+rerank", True, True)]
    rows = []
    for qset, items in (("A", gen), ("B", off)):
        for it in items:
            if qset == "A":
                g = set().union(*(gmap[c] for c in it["chunks"]))
                is_gold = g.__contains__
            else:
                is_gold = (lambda gl: lambda i: any(x["file"] in R.recs[i]["file_path"] and x["page"] == R.recs[i]["page"]
                                                    for x in gl))(it["gold"])
            row = dict(set=qset, id=it["id"], lang=it["lang"], template=it["template"], q=it["q"])
            rw = rewrite(it["q"], model=llm.MODEL_FAST)
            for name, use_rw, rr in configs:
                hits, parts = R.search(it["q"], k=10, rewrites=rw if use_rw else None, rerank=rr, return_parts=True)
                row[name] = rank_of([idx_of[h["id"]] for h in hits], is_gold)
                if name == "hybrid":
                    row["dense"] = rank_of(parts.get("dense", [])[:10], is_gold)
                    row["bm25"] = rank_of(parts["bm25"][:10], is_gold)
            rows.append(row)
        print(f"set {qset} done", flush=True)

    report = {}
    for qset in ("A", "B"):
        sub = [r for r in rows if r["set"] == qset]
        report[qset] = {m: {lang: summarize([r for r in sub if r["lang"] == lang], m) for lang in LANGS + ("all",)}
                        for m in ("dense", "bm25") + tuple(c[0] for c in configs)}
        for m in report[qset]:
            report[qset][m]["all"] = summarize(sub, m)
        print(f"\n=== set {qset} ({'generated, gold = evidence record' if qset == 'A' else 'official + translations, gold = page'})")
        print(f"{'method':15} {'lang':4} {'n':>4} {'hit@1':>6} {'hit@3':>6} {'hit@5':>6} {'hit@10':>6} {'MRR':>6}")
        for m, per in report[qset].items():
            for lang, s in per.items():
                if s:
                    print(f"{m:15} {lang:4} {s['n']:4} {s['hit@1']:6.2f} {s['hit@3']:6.2f} {s['hit@5']:6.2f} "
                          f"{s['hit@10']:6.2f} {s['MRR']:6.3f}")
            print()
    # set B: the same question in four languages side by side
    print("set B, hybrid+rw-8b rank of the gold page per language (- = not in top 10):")
    by = defaultdict(dict)
    for r in rows:
        if r["set"] == "B":
            by[r["id"].split("-")[0] + "-" + r["id"].split("-")[1]][r["lang"]] = r
    for qid, d in sorted(by.items()):
        print(f"  {qid:7} " + "  ".join(f"{l}:{(d[l]['+rw-8b'] if l in d else '·') or '-':>2}/"
                                         f"{(d[l]['dense'] if l in d else '·') or '-':>2}" for l in LANGS)
              + "   (fused/dense)")
    # set A per template x language (hybrid+rw)
    print("\nset A hit@5 (+rw-8b) by template and language:")
    tmpl = sorted({r["template"] for r in rows if r["set"] == "A"})
    print(f"  {'template':22}" + "".join(f"{l:>9}" for l in LANGS))
    for t in tmpl:
        cells = []
        for l in LANGS:
            sub = [r for r in rows if r["set"] == "A" and r["template"] == t and r["lang"] == l]
            cells.append(f"{sum((r['+rw-8b'] or 99) <= 5 for r in sub)}/{len(sub)}" if sub else "-")
        print(f"  {t:22}" + "".join(f"{c:>9}" for c in cells))
    out = config.ARTIFACTS / "eval_multilingual.json"
    json.dump({"summary": report, "rows": rows}, open(out, "w"), ensure_ascii=False, indent=1)
    print("saved", out)


if __name__ == "__main__":
    main()
