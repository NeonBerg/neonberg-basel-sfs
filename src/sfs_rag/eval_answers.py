"""End-to-end evaluation. Default: the 20 development questions (training 10 + extra 10).
Final checks only, never for tuning: --set test (the 5 official test questions, gold eval/test_gold.json) and
--set aug-test (Sid's 143 generated held-out questions, artifacts/sid_practice/SFS_augmented_test.jsonl).

Scores per question:
  type    : answer type matches the expected one (answer / no_answer / clarify; eval/dev_gold.json)
  facts   : share of numbers and product codes from the must-have facts (training set) or the reviewed
            answer (extra set) that appear in our answer - an automatic proxy, read the answers too
  source  : the answer cites a gold page (gold file + page); '-' when the question has no gold page
  equiv   : looser: a cited page is a gold page OR holds all the question's key facts (eval_retrieval.FACTS),
            e.g. the same table in the catalogue instead of the product sheet
  time    : response time in seconds (cached LLM replies make reruns faster: measure on a first run)

    python -m sfs_rag.eval_answers [--no-rerank] [--set dev|test|aug-test] [--limit N]
"""
import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

from . import config, llm
from .answer import Assistant, _pages
from .eval_retrieval import FACTS, has_facts, load_questions

TYPE_MAP = {"answer": "answer", "not_documented": "no_answer", "out_of_scope": "no_answer", "clarify": "clarify"}
_CODE_RE = re.compile(r"\b[A-Z]{1,5}(?:/[A-Z]{1,3})?(?:-[A-Z0-9]{1,4})*-\d+(?:[.,]\d+)?(?:[x×]\d+)?n?\b")
_NUM_RE = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s.lower().replace("×", "x").replace(",", ".").replace("–", "-"))


def key_facts(text: str) -> list[str]:
    facts = _CODE_RE.findall(text) + [n for n in _NUM_RE.findall(text) if len(n.replace(",", "").replace(".", "")) >= 2]
    out = []
    for f in facts:
        if _norm(f) not in [_norm(x) for x in out]:
            out.append(f)
    return out


EXPECT = {"Answer": "answer", "No answer": "no_answer", "Clarifying question": "clarify"}


def load_set(name):
    """-> (reference text per id, [(id, question, gold)], extra row fields per id)."""
    if name == "dev":
        ref = {}
        for f in ("SFS_training_set_10.jsonl", "SFS_extra_training_set_10.jsonl"):
            for line in open(config.REPO / "practice_set" / f, encoding="utf-8"):
                r = json.loads(line)
                ref[r["ID"]] = r.get("Must-have facts") or r.get("Reviewed answer") or ""
        return ref, load_questions(), {}
    if name == "test":
        rs = [json.loads(l) for l in open(config.REPO / "practice_set" / "SFS_test_set_5.jsonl", encoding="utf-8")]
        gold = {g["id"]: g for g in json.load(open(config.REPO / "eval" / "test_gold.json"))["questions"]}
        return ({r["ID"]: r["Must-have facts"] or "" for r in rs},
                [(r["ID"], r["Question"], gold[r["ID"]]) for r in rs],
                {r["ID"]: {"lang": r["Language"]} for r in rs})
    rs = [json.loads(l) for l in open(config.ARTIFACTS / "sid_practice" / "SFS_augmented_test.jsonl", encoding="utf-8")]
    qs = []
    for r in rs:
        gold = [{"file": r["Source path"], "page": r["Page"]}] if r.get("Source path") else []
        qs.append((r["ID"], r["Question"], {"expect": EXPECT[r["Expected result"]], "gold": gold}))
    return ({r["ID"]: r["Must-have facts"] or "" for r in rs}, qs,
            {r["ID"]: {"lang": r["Language"], "template": r["Template"]} for r in rs})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--out", default=None, help="file name under artifacts/ (default eval_answers[_<set>].json)")
    ap.add_argument("--set", default="dev", choices=("dev", "test", "aug-test"))
    ap.add_argument("--limit", type=int, default=None, help="first N questions only (smoke test)")
    ap.add_argument("--workers", type=int, default=1, help="questions answered in parallel (times then include "
                    "gateway contention; use 1 to measure response time)")
    args = ap.parse_args()
    ref, questions, meta = load_set(args.set)
    if args.limit:
        questions = questions[:args.limit]
    A = Assistant(rerank=args.rerank)
    def run(item):
        t = time.time()
        a = A.answer(item[1])
        return a, time.time() - t

    with ThreadPoolExecutor(args.workers) as ex:
        results = list(ex.map(run, questions))
    rows = []
    for (qid, q, g), (a, dt) in zip(questions, results):
        kf = key_facts(ref[qid].split("KI Konfidenz")[0])
        found = [f for f in kf if _norm(f) in _norm(a["answer"])]
        src = None
        if g["gold"]:
            src = any(gg["file"] in s["file"] and gg["page"] == s["page"] for gg in g["gold"] for s in a["sources"])
        equiv = src
        if g["gold"] and not src and qid in FACTS:
            equiv = any(has_facts(" ".join(p["text"] for p in _pages().get((s["file"], s["page"]), [])), FACTS[qid])
                        for s in a["sources"])
        rows.append(dict(id=qid, **meta.get(qid, {}), expect=g["expect"], got=TYPE_MAP.get(a["type"], a["type"]), conf=a["confidence"],
                         facts=f"{len(found)}/{len(kf)}" if kf else "-", facts_frac=len(found) / len(kf) if kf else None,
                         missing=[f for f in kf if f not in found], source=src, equiv=equiv, time=round(dt, 1),
                         unsupported=a["unsupported_numbers"], answer=a["answer"],
                         fallback="fallback" in a.get("timings_s", {}), reasoning=a.get("reasoning")))
        print(f"\n=== {qid} [{g['expect']} -> {a['type']}, {a['confidence']}, {dt:.1f}s] {q}\n{a['answer']}", flush=True)

    print(f"\n{'id':7} {'expect':9} {'got':9} {'type':4} {'facts':6} {'source':6} {'equiv':6} {'conf':6} {'time':>5}  "
          f"missing / unsupported")
    for r in rows:
        ok = "ok" if r["expect"] == r["got"] else "X"
        src = "-" if r["source"] is None else ("ok" if r["source"] else "X")
        eq = "-" if r["equiv"] is None else ("ok" if r["equiv"] else "X")
        print(f"{r['id']:7} {r['expect']:9} {r['got']:9} {ok:4} {r['facts']:6} {src:6} {eq:6} {r['conf']:6} {r['time']:5.1f}  "
              f"{', '.join(r['missing'][:4])}{' | unsupported: ' + ', '.join(r['unsupported']) if r['unsupported'] else ''}")
    n = len(rows)
    ff = [r["facts_frac"] for r in rows if r["facts_frac"] is not None]
    sr = [r["source"] for r in rows if r["source"] is not None]
    ans = [r for r in rows if r["expect"] == "answer"]
    times = sorted(r["time"] for r in rows)
    summary = {
        "type_accuracy": f"{sum(r['expect'] == r['got'] for r in rows)}/{n}",
        "facts_mean": round(sum(ff) / len(ff), 2) if ff else None,
        "source_accuracy": f"{sum(sr)}/{len(sr)}",
        "answer_questions_source_accuracy": f"{sum(1 for r in ans if r['source'])}/{len(ans)}",
        "source_equiv_accuracy": f"{sum(1 for r in rows if r['equiv'])}/{len(sr)}",
        "time_p50_s": times[n // 2], "time_p95_s": times[min(n - 1, int(n * 0.95))], "time_max_s": times[-1],
    }
    groups = {}
    for key in ("lang", "template"):
        if any(key in r for r in rows):
            groups[key] = {}
            for v in sorted({r[key] for r in rows}):
                rs = [r for r in rows if r[key] == v]
                gf = [r["facts_frac"] for r in rs if r["facts_frac"] is not None]
                gs = [r["source"] for r in rs if r["source"] is not None]
                groups[key][v] = {"n": len(rs), "type": f"{sum(r['expect'] == r['got'] for r in rs)}/{len(rs)}",
                                  "facts": round(sum(gf) / len(gf), 2) if gf else None,
                                  "source": f"{sum(gs)}/{len(gs)}" if gs else "-"}
    summary["n"] = n
    summary["set"] = args.set
    summary["model"] = llm.MODEL
    summary["fallbacks"] = sum(1 for r in rows if r.get("fallback"))
    print("\n" + json.dumps(summary, indent=1))
    if groups:
        print(json.dumps(groups, indent=1, ensure_ascii=False))
        summary["groups"] = groups
    default = "eval_answers.json" if args.set == "dev" else f"eval_answers_{args.set.replace('-', '_')}.json"
    out = config.ARTIFACTS / (args.out or default)
    json.dump({"summary": summary, "rows": rows}, open(out, "w"), ensure_ascii=False, indent=1)
    print("saved", out)


if __name__ == "__main__":
    main()
