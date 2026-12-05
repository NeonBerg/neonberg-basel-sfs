"""Representative record subset for local embedding tests: every record on a dev-question gold page (training + extra
training only) first, then a deterministic spread over category x language x length. Writes <out>/records.jsonl.
  python make_subset.py <records.jsonl> <out_dir> <n>"""
import collections
import json
import os
import random
import sys
from pathlib import Path


def main():
    src, out, n = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
    repo = Path(os.environ["SFS_PIPELINE_REPO"])
    recs = [json.loads(l) for l in open(src, encoding="utf-8")]
    gold = json.load(open(repo / "eval" / "dev_gold.json", encoding="utf-8"))["questions"]
    gp = [(g["file"], g["page"]) for q in gold for g in q["gold"]]
    pick = [i for i, r in enumerate(recs) if any(f in r["file_path"] and p == r["page"] for f, p in gp)][: n // 2]
    rng = random.Random(42)
    strata = collections.defaultdict(list)
    for i, r in enumerate(recs):
        if i not in set(pick):
            strata[(r["category"], r["language"], len(r["embed_text"]) > 1500)].append(i)
    keys = sorted(strata)
    for k in keys:
        rng.shuffle(strata[k])
    while len(pick) < n and any(strata.values()):
        for k in keys:
            if strata[k] and len(pick) < n:
                pick.append(strata[k].pop())
    gold_n = sum(1 for i in pick if any(f in recs[i]["file_path"] and p == recs[i]["page"] for f, p in gp))
    pick = sorted(pick[:n])                       # keep the original id order
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "records.jsonl", "w", encoding="utf-8") as f:
        for i in pick:
            f.write(json.dumps(recs[i], ensure_ascii=False) + "\n")
    c = collections.Counter(recs[i]["category"] for i in pick)
    print(f"subset {len(pick)} records ({gold_n} on gold pages), categories {len(c)}, languages "
          f"{dict(collections.Counter(recs[i]['language'] for i in pick))}, max chars {max(len(recs[i]['embed_text']) for i in pick)}")


if __name__ == "__main__":
    main()
