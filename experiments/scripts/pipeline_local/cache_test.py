"""Incremental embedding cache test for sfs_rag.embed (unchanged code), in a copy of a finished artifact dir.
Step 1: re-run on identical records            -> expect 0 embedded, vectors bit-identical.
Step 2: change 1 record's embed_text, add 1 new record, delete 1 record -> expect 2 embedded; unchanged vectors identical.
  python cache_test.py <finished_dir> <work_dir> <extra_records.jsonl>     (env as for embed)"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np


def run(d):
    env = {**os.environ, "SFS_ARTIFACTS": str(d)}
    r = subprocess.run([sys.executable, "-m", "sfs_rag.embed"], env=env, capture_output=True, text=True, encoding="utf-8")
    m = re.search(r"records (\d+) \| reused (\d+) \| to embed (\d+)", r.stdout)
    if not m:
        sys.exit("embed failed:\n" + r.stdout[-800:] + r.stderr[-1500:])
    return tuple(map(int, m.groups()))


def load(d):
    meta = json.load(open(d / "embeddings.meta.json"))
    return dict(zip(meta["ids"], np.load(d / "embeddings.npy")))


def main():
    src, work, extra = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(src, work)
    before = load(work)
    print("step1 rerun identical: records %d reused %d embedded %d" % run(work))
    after = load(work)
    print("step1 vectors bit-identical:", all(np.array_equal(before[k], after[k]) for k in before))
    recs = [json.loads(l) for l in open(work / "records.jsonl", encoding="utf-8")]
    have = {r["id"] for r in recs}
    new = next(json.loads(l) for l in open(extra, encoding="utf-8") if json.loads(l)["id"] not in have)
    changed_id, removed_id = recs[0]["id"], recs[-1]["id"]
    recs[0]["embed_text"] += " (changed)"
    recs = recs[:-1] + [new]
    recs.sort(key=lambda r: r["id"])
    with open(work / "records.jsonl", "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("step2 1 changed + 1 added + 1 removed: records %d reused %d embedded %d" % run(work))
    final = load(work)
    same = [k for k in final if k in before and k != changed_id]
    print("step2 unchanged vectors bit-identical:", all(np.array_equal(before[k], final[k]) for k in same), len(same),
          "| changed vector differs:", not np.array_equal(before[changed_id], final[changed_id]),
          "| removed id dropped:", removed_id not in final, "| new id present:", new["id"] in final)
    # a different model name must not reuse vectors (embed.py discards the cache when meta.model differs)
    meta = json.load(open(work / "embeddings.meta.json"))
    print("meta model:", meta["model"], "dim", meta["dim"])


if __name__ == "__main__":
    main()
