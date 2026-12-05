"""Retrieval evaluation on the 20 development questions (training 10 + extra 10).

A question counts as a hit@k when any gold (file, page) appears in the top-k results.
Compares hybrid retrieval with and without Apertus query rewrite (8B / 70B) and cross-encoder reranking.
facts@5 is looser: a top-5 hit contains the question's key facts, gold page or not. The test set is never touched.
Rewrites come from the LLM cache: run `python -m sfs_rag.rewrite` on a login node first.

    python -m sfs_rag.eval_retrieval
"""
import json
import re
import time

from . import config
from .retrieve import Retriever

KS = (1, 3, 5, 10)

# Key facts per question, taken from must-have facts / reviewed answers. All must appear on one page.
FACTS = {
    "FS-003": ["2156413", "300"],
    "FS-004": ["seam fastening", "field fastening"],
    "FS-006": ["12,5"],
    "FS-009": ["300", "700"],
    "FS-017": ["2155075"],
    "FS-032": ["dt-4,8"],
    "FS-X01": ["fi-r-20"],
    "FS-X02": ["isofast", "isotak"],
    "FS-X03": ["isofast", "isotak"],
    "FS-X04": ["flamme|flame"],
    "FS-X05": ["1756723"],
    "FS-X06": ["1814780"],
    "FS-X07": ["dt-4,8|ti-6,3"],
    "FS-X08": ["durocoat"],
    "FS-X09": ["210"],
    "FS-X10": ["magnet"],
}


def norm(s):
    s = s.lower().replace("×", "x").replace(" ", " ")
    return re.sub(r"\s+", " ", s)


def has_facts(text, facts):
    t = norm(text)
    return all(any(alt in t for alt in f.split("|")) for f in facts)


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


def run_config(R, questions, rewrites, rerank):
    rows, lat = [], []
    for qid, q, g in questions:
        t = time.time()
        hits, parts = R.search(q, k=10, rewrites=rewrites.get(qid) if rewrites else None, rerank=rerank,
                               return_parts=True)
        lat.append(time.time() - t)
        facts = FACTS.get(qid)
        rows.append(dict(id=qid, rank=first_hit(hits, g["gold"]),
                         facts5=any(has_facts(h["text"], facts) for h in hits[:5]) if facts else None,
                         parts={n: first_hit([R.recs[i] for i in idx[:10]], g["gold"]) for n, idx in parts.items()},
                         top1=hits[0]["citation"]))
    return rows, sorted(lat)


def summarize(rows):
    n = len(rows)
    out = {f"hit@{k}": sum(1 for r in rows if (r["rank"] or 99) <= k) for k in KS}
    out["MRR"] = round(sum(1 / r["rank"] for r in rows if r["rank"]) / n, 3)
    fr = [r for r in rows if r["facts5"] is not None]
    out["facts@5"] = f"{sum(1 for r in fr if r['facts5'])}/{len(fr)}"
    return out


def main():
    from . import llm
    from .rewrite import rewrite

    t0 = time.time()
    R = Retriever()
    print(f"retriever ready in {time.time() - t0:.1f}s on {R.device}, {len(R.recs)} records")
    questions = [(qid, q, g) for qid, q, g in load_questions() if g["gold"]]
    rw = {m: {qid: rewrite(q, model=m) for qid, q, _ in questions} for m in (llm.MODEL_FAST, llm.MODEL_PLAIN)}
    configs = [("hybrid", None, False), ("+rw-8b", rw[llm.MODEL_FAST], False), ("+rw-70b", rw[llm.MODEL_PLAIN], False),
               ("+rerank", None, True), ("+rw-8b+rerank", rw[llm.MODEL_FAST], True),
               ("+rw-70b+rerank", rw[llm.MODEL_PLAIN], True)]
    results, summary = {}, {}
    for name, rws, rr in configs:
        rows, lat = run_config(R, questions, rws, rr)
        if rr and name == "+rerank":  # first rerank call loads the model: rerun for honest latency
            rows, lat = run_config(R, questions, rws, rr)
        results[name] = rows
        summary[name] = summarize(rows)
        summary[name]["p50_ms"] = round(lat[len(lat) // 2] * 1000)
        summary[name]["max_ms"] = round(lat[-1] * 1000)

    base = results["hybrid"]
    print(f"\nper-method ranks of the original query (top 10):")
    print(f"{'id':8} {'dense':>6} {'bm25':>6} {'exact':>6}")
    for r in base:
        print(f"{r['id']:8} " + " ".join(f"{(r['parts'].get(n) or '-'):>6}" for n in ("dense", "bm25", "exact")))
    names = [c[0] for c in configs]
    print(f"\ngold-page rank in the top 10 per setup:")
    print(f"{'id':8} " + " ".join(f"{n:>15}" for n in names))
    for i, r in enumerate(base):
        print(f"{r['id']:8} " + " ".join(f"{(results[n][i]['rank'] or '-'):>15}" for n in names))
    print(f"\nquestions with gold pages: {len(base)}  (facts@5 = a top-5 hit contains the key facts, gold page or not)")
    print(f"{'setup':16} hit@1 hit@3 hit@5 hit@10   MRR  facts@5  p50 ms  max ms")
    for n in names:
        s = summary[n]
        print(f"{n:16} {s['hit@1']:5} {s['hit@3']:5} {s['hit@5']:5} {s['hit@10']:6} {s['MRR']:5.3f} {s['facts@5']:>8} "
              f"{s['p50_ms']:7} {s['max_ms']:7}")
    print("(latency = retrieval only; rewrites come from the LLM cache, add the rewrite call time at runtime)")
    out = config.ARTIFACTS / "eval_retrieval.json"
    json.dump({"summary": summary, "per_question": results}, open(out, "w"), indent=1, ensure_ascii=False)
    print("saved", out)


if __name__ == "__main__":
    main()
