#!/bin/bash
#SBATCH --job-name=sfs-serve
#SBATCH --partition=boost_usr_prod
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --gres=gpu:1
#SBATCH --mem=64G
#SBATCH --time=04:00:00
#SBATCH --output=jobs/logs/%x-%j.out
# Retrieval server on one GPU (compute nodes have no internet; the answer step runs on the login node and
# calls this server). Writes its URL to artifacts/retrieval_server.json.
#   sbatch -A <YOUR_PROJECT_ACCOUNT> jobs/serve_cineca.sbatch            # normal queue, up to 4 h
#   sbatch -A <YOUR_PROJECT_ACCOUNT> --qos=boost_qos_dbg -t 00:30:00 jobs/serve_cineca.sbatch   # quick test
# Then on the login node: python -m sfs_rag.answer "..."   (uses the server automatically)
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$(pwd)}"
export HF_HOME="$PWD/.hf_cache" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export PYTHONPATH="$PWD/src"
.venv/bin/python -m sfs_rag.server --port "${SFS_PORT:-8765}"
