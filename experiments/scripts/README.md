# Scripts

Local tools used for the experiments in this folder. Every path comes from an argument or an environment
variable. Outputs go to folders outside the repository; nothing here writes document content into Git.

## `pipeline_local/`: Nitish's retrieval pipeline on Windows (feature/pipeline, unchanged)

| Script | Purpose |
|---|---|
| `setup_env.ps1` | conda env (Python 3.12), PyTorch cu128 (needed for RTX 50-series GPUs), pinned requirements, 0.6B model download (8B only with `-Download8B`) |
| `fetch_corpus.ps1` | PowerShell port of `scripts/fetch_corpus.sh` (pinned commits; `-Latest -Dest <folder>` for newest branch heads) |
| `fetch_model.py` | Hugging Face download with a stall watchdog and resume |
| `build_records_ours.py` | Adapter: our `verified-corpus` → Nitish's record schema (`--mode e2` verified only, `e3` + OCR; `--no-validated-facts`) |
| `build_complement.py` | Baseline + complementary records from our corpus (`--mode e5`, `e6`, `e5e6`; `--report-only` gives candidate counts and embedding cost) |
| `make_subset.py` | Representative record subsets (gold pages capped at half) for smoke tests |
| `measure_embed.py` | Runs `sfs_rag.embed` unchanged, reports CUDA, peak VRAM, peak RAM, throughput, output shape |
| `cache_test.py` | Incremental-cache test (identical rerun; changed + added + removed record) |
| `smoke_eval.py` | Offline retrieval evaluation (hybrid only, no LLM calls); `--exact-fix` applies the E4 local patch |
| `trunc.py` | Token counts and truncation at 1,024 with the Qwen3 tokenizer |
| `diagnose.py` | Per question: gold-page records, dense and BM25 ranks, product-list ordering in exact lookup |
| `citations.py` | Top-5 citation support against an independent page text; gold-source consistency |

Environment variables: `PYTHONPATH=<worktree>\src`, `SFS_PIPELINE_REPO` (worktree), `SFS_ARTIFACTS` (one folder
per model and corpus), `SFS_LOCAL_ARTIFACTS` (root of the local artifact folders), `HF_HOME`,
`SFS_EMBED_MODEL=Qwen/Qwen3-Embedding-0.6B`, `HF_HUB_OFFLINE=1`.

## `ocr_region/`: region-based table OCR prototype

`common.py` holds the rendering, Tesseract, orientation detection and exact metrics: bit-parallel Levenshtein
and LCS, with no extra dependencies. `region.py` recovers the vector cell grid, chooses rotation by measured OCR
quality, assigns words to cells and finds symbol marks by pixel ink.

Environment variables: `SFS_DATASET_DIR`, `SFS_OCR_EVAL_OUT` (private output folder), `TESSERACT_EXE`,
`TESSDATA_FAST`, `TESSDATA_BEST`. `region.py` expects a page sample file produced by the private benchmark
step, which is not included.

## `vlm/`: Qwen2.5-VL-7B local test (discontinued)

`vlm.py` starts `llama-server` and sends table or page transcription requests (temperature 0). Every output is
marked generated and unverified. `vlm_tiles.py` runs the strip-wise table test against pixel-ink marks.
Environment variable: `SFS_TOOLS_DIR` (llama.cpp build and GGUF weights, outside the repository).
