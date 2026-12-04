#!/bin/bash
#SBATCH --job-name=sfs-embed
#SBATCH --partition=boost_usr_prod
#SBATCH --qos=boost_qos_dbg
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --gres=gpu:1
#SBATCH --mem=64G
#SBATCH --time=00:30:00
#SBATCH --output=jobs/logs/%x-%j.out
# Cineca Leonardo Booster (A100 64 GB). Build index records, embed them on one GPU, evaluate retrieval.
# Submit from the repo root with your project account:
#   mkdir -p jobs/logs && sbatch -A <YOUR_PROJECT_ACCOUNT> jobs/embed_cineca.sbatch
# boost_qos_dbg = short debug QoS (max 30 min), usually starts fast; drop that line to use the normal queue.
# Compute nodes have no internet: run scripts/setup_env.sh (models) and scripts/fetch_corpus.sh on a login node first.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$(pwd)}"
# Load a Python/CUDA module only if your venv needs it (check: module avail python cuda)
# module load python cuda
export HF_HOME="$PWD/.hf_cache" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export PYTHONPATH="$PWD/src" SFS_LLM_OFFLINE=1   # eval replays cached rewrites (run sfs_rag.rewrite on a login node first)
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
.venv/bin/python -m sfs_rag.build_records
.venv/bin/python -m sfs_rag.embed
.venv/bin/python -m sfs_rag.eval_retrieval
