"""Token truncation at max_seq_length=1024 (embed.load_model) with the 0.6B tokenizer: counts only.
  python trunc.py <records.jsonl> [...]"""
import json
import os
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")
from transformers import AutoTokenizer  # noqa: E402

tok = AutoTokenizer.from_pretrained("Qwen/Qwen3-Embedding-0.6B")
for path in sys.argv[1:]:
    texts = [json.loads(l)["embed_text"] for l in open(path, encoding="utf-8")]
    n = [len(x) for x in tok(texts, add_special_tokens=True)["input_ids"]]
    n.sort()
    over = [x for x in n if x > 1024]
    print(f"{path.split(os.sep)[-2]:22s} records {len(n):6d} | tokens p50 {n[len(n) // 2]} p95 {n[int(len(n) * .95)]} max {n[-1]} "
          f"| >1024 (truncated): {len(over)} ({len(over) / len(n):.2%}), tokens lost {sum(x - 1024 for x in over)}")
