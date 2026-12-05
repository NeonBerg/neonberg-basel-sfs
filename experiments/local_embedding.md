# Local embedding: Nitish's pipeline on a laptop GPU

Goal: run `feature/pipeline` (`7141929`) end to end on a Windows laptop without changing its code, and find a
local embedding option. Qwen/Qwen3-Embedding-0.6B is our **local backup**. The production model stays
Nitish's Qwen3-Embedding-8B on the cluster.

## Hardware and environment

| Item | Value |
|---|---|
| GPU | RTX 5070 Laptop, 8,151 MiB, compute capability 12.0 (Blackwell), driver 621.14 |
| CPU / RAM | i9-14900HX, 15.7 GB (about 2–3 GB free with a browser and IDE open) |
| Python | 3.12 conda env (the pipeline's `numpy==2.5.5` pin needs ≥ 3.12) |
| PyTorch | 2.11.0+cu128, the CUDA 12.8 build. The pipeline's default cu126 build has no sm_120 kernels. |
| Pipeline packages | `requirements-pipeline.txt` exactly as pinned (sentence-transformers 6.3.0, transformers 5.26.0, bm25s 0.3.17, …) |

**Windows setup** (`scripts/pipeline_local/`):
- **Setup:** `setup_env.ps1` replaces `scripts/setup_env.sh`. It creates the conda env, installs the cu128
  PyTorch build and the pinned requirements, and downloads only the 0.6B model unless `-Download8B` is given.
  It needs no `.env` or API key.
- **Corpora:** `fetch_corpus.ps1` replaces `scripts/fetch_corpus.sh`, with the same pinned commits. `-Latest`
  writes to a separate folder.
- **Model download:** `fetch_model.py` adds a stall watchdog that kills and resumes a stalled Hugging Face
  download. The 0.6B download stalled once at 600 MB and then finished at 25.5 MB/s.
- **Isolation:** the pipeline ran in a detached `git worktree`. Corpora, records, embeddings and the model cache
  stay outside any repository, in a separate folder per model and corpus.

## Can the 8B model run locally?

No, not with this code on this machine.
- **Memory:** Qwen3-Embedding-8B in bf16 is about 15 GB of weights, against 8 GB of VRAM; Nitish's documentation
  asks for ≥ 24 GB.
- **No quantization hook:** `embed.load_model()` fixes bf16 and exposes no setting for quantization. 4-bit
  loading would need a code change, and on-the-fly quantization still downloads the 16 GB checkpoint.
- **GGUF:** a GGUF build would bypass the sentence-transformers code path (llama.cpp).
- **Incompatible vectors:** any quantized variant produces vectors that must not be mixed with the bf16 index.

No 8B weights were downloaded.

## 0.6B performance

| Run | Records | Encode time | Throughput | Peak VRAM, torch / whole GPU | Peak process RAM / commit |
|---|---|---|---|---|---|
| Smoke test | 32 | 19.9 s (incl. warm-up) | – | 1.6 / 2.3 GB | – |
| Subset | 256 | 38.0 s | 6.7 rec/s | 1.6 / 2.4 GB | 2.0 / 5.6 GB |
| Full baseline (E1) | 10,012 | 660 s | 15.2 rec/s | 1.6 / 2.7 GB | 2.1 / 6.0 GB |
| Full, our corpus (E2) | 11,155 | 880 s | 12.7 rec/s | 4.35 / 5.7 GB | 2.1 / 9.0 GB |

- **Output:** 1,024 dimensions, all finite, norms 0.998–1.004.
- **Why E2 needs more VRAM:** 12% of its records reach the 1,024-token limit.
- **Query latency:** p50 65–76 ms on the full index (A100 with 8B: 30 ms). The first query after loading takes
  4–22 s of warm-up.

## Incremental cache (`sfs_rag.embed`)

| Test | Result |
|---|---|
| Re-run on identical records (32) | 32 reused, 0 embedded, vectors bit-identical |
| 1 changed + 1 added + 1 removed | 30 reused, 2 embedded; unchanged vectors bit-identical, changed vector differs, removed ID dropped |
| E3 from E2's cache | 11,155 reused, 715 embedded (35.8 s) |
| E5 / E6 from baseline + E2 caches | 0 and 55 embedded |

**Caution:** the cache is discarded silently when the model name changes, so two models sharing one artifacts
folder overwrite each other. Use one folder per model.

## Retrieval: 0.6B locally against Nitish's 8B

| Setup | hit@1 | hit@3 | hit@5 | hit@10 | MRR | facts@5 |
|---|---|---|---|---|---|---|
| BM25 + exact only (local) | 4 | 6 | 6 | 6 | 0.284 | 9/16 |
| Hybrid, 0.6B (local) | 6 | 6 | 7 | 8 | 0.375 | 10/16 |
| Hybrid, 8B (Nitish, A100, documented) | 5 | 6 | 6 | 8 | 0.333 | 12/16 |

- **No clear winner:** the 0.6B run is not clearly better or worse than 8B. On 17 questions the differences are
  within one or two questions, and the 8B numbers come from Nitish's document, not from a local re-run.
- **Cross-lingual retrieval:** 8B keeps an advantage on facts@5.
- **Use:** the 0.6B model is a working offline backup for demos and development on a laptop.

## Pipeline issues found while running it locally

1. **Dense search crashes on small indexes:** `Retriever.dense()` always requests the top 100, so any index with
   fewer than 100 records fails with `RuntimeError: selected index k out of range`.
2. **The evaluation calls the gateway:** `eval_retrieval.main()` always calls the Apertus gateway for query
   rewrites. Offline evaluation needs the wrapper `scripts/pipeline_local/smoke_eval.py`, which runs only the
   hybrid configuration and forces offline mode.
3. **The cache ignores model changes:** see the caution above.
4. **Ordering in exact lookup:** see [technical_findings.md](technical_findings.md).

## Reproduce

```powershell
.\setup_env.ps1 -Repo <feature/pipeline worktree> -HfHome <model cache>
.\fetch_corpus.ps1 -Repo <worktree>
$env:PYTHONPATH="<worktree>\src"; $env:HF_HOME="<model cache>"; $env:HF_HUB_OFFLINE="1"
$env:SFS_EMBED_MODEL="Qwen/Qwen3-Embedding-0.6B"; $env:SFS_ARTIFACTS="<one folder per model and corpus>"
python -m sfs_rag.build_records            # or scripts/pipeline_local/build_records_ours.py for our corpus
python measure_embed.py                    # runs sfs_rag.embed unchanged, records VRAM/RAM/throughput
python smoke_eval.py --dense --out eval.json [--exact-fix]
```
