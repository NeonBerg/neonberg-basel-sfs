#!/bin/bash -l
#SBATCH --job-name=sfs-embed
#SBATCH --partition=a100mig
#SBATCH --gres=gpu:a100med:1
#SBATCH --time=00:15:00
#SBATCH --output=jobs/logs/%x-%j.out
# Build index records, embed them on one GPU, then run the retrieval evaluation.
# Submit from the repo root:  sbatch jobs/embed_alex.sbatch
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$(pwd)}"
module load python/3.12-base cuda/12.8.1 >/dev/null 2>&1 || true
export HF_HOME="$PWD/.hf_cache" HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export PYTHONPATH="$PWD/src"
nvidia-smi --query-gpu=name,memory.total --format=csv
.venv/bin/python -m sfs_rag.build_records
.venv/bin/python -m sfs_rag.embed
.venv/bin/python -m sfs_rag.eval_retrieval
