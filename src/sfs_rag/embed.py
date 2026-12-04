"""Embed all index records on the GPU with Qwen3-Embedding (incremental).

Records whose embed_text is unchanged since the last run reuse their stored vector, so adding
improved OCR later only embeds the new/changed records.

    python -m sfs_rag.embed            # run inside a GPU job (jobs/embed_*.sbatch)
"""
import hashlib
import json
import time

import numpy as np
import torch

from . import config


def _hash(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


def load_model(device="cuda"):
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(
        config.EMBED_MODEL, device=device,
        model_kwargs={"torch_dtype": torch.bfloat16 if device == "cuda" else torch.float32},
        tokenizer_kwargs={"padding_side": "left"},
    )
    model.max_seq_length = 1024
    return model


def encode_queries(model, queries, batch_size=32):
    return model.encode(queries, prompt_name="query", batch_size=batch_size,
                        normalize_embeddings=True, convert_to_numpy=True)


def main():
    assert torch.cuda.is_available(), "No GPU visible: run this inside a GPU job (jobs/embed_*.sbatch)"
    print("GPU:", torch.cuda.get_device_name(0), "| model:", config.EMBED_MODEL)
    recs = [json.loads(l) for l in open(config.RECORDS, encoding="utf-8")]
    ids = [r["id"] for r in recs]
    texts = [r["embed_text"] for r in recs]
    hashes = [_hash(t) for t in texts]

    cached = {}
    if config.EMBEDDINGS.exists() and config.EMBED_META.exists():
        meta = json.load(open(config.EMBED_META))
        if meta.get("model") == config.EMBED_MODEL:
            old = np.load(config.EMBEDDINGS)
            cached = {(i, h): old[k] for k, (i, h) in enumerate(zip(meta["ids"], meta["hashes"]))}

    todo = [k for k, key in enumerate(zip(ids, hashes)) if key not in cached]
    print(f"records {len(recs)} | reused {len(recs) - len(todo)} | to embed {len(todo)}")

    model = load_model()
    dim = model.get_sentence_embedding_dimension()
    out = np.zeros((len(recs), dim), dtype=np.float32)
    for k, key in enumerate(zip(ids, hashes)):
        if key in cached:
            out[k] = cached[key]
    if todo:
        t0 = time.time()
        order = sorted(todo, key=lambda k: len(texts[k]))  # length-sorted batches = less padding
        vecs = model.encode([texts[k] for k in order], batch_size=64, normalize_embeddings=True,
                            convert_to_numpy=True, show_progress_bar=True)
        for k, v in zip(order, vecs):
            out[k] = v
        print(f"embedded {len(todo)} in {time.time() - t0:.1f}s")

    np.save(config.EMBEDDINGS, out)
    json.dump({"model": config.EMBED_MODEL, "dim": dim, "ids": ids, "hashes": hashes}, open(config.EMBED_META, "w"))
    print("saved", config.EMBEDDINGS, out.shape)


if __name__ == "__main__":
    main()
