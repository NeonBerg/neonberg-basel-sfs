#!/bin/bash
#SBATCH --job-name=sfs-eval
#SBATCH --partition=boost_usr_prod
#SBATCH --qos=boost_qos_dbg
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --gres=gpu:1
#SBATCH --mem=64G
#SBATCH --time=00:20:00
#SBATCH --output=jobs/logs/%x-%j.out
# Retrieval evaluation (hybrid vs + query rewrite vs + reranker) on one GPU. Needs artifacts/ from embed_cineca.sbatch
# and the LLM cache: run `python -m sfs_rag.rewrite` on a login node first (compute nodes have no internet).
#   sbatch -A <YOUR_PROJECT_ACCOUNT> jobs/eval_cineca.sbatch
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$(pwd)}"
export HF_HOME="$PWD/.hf_cache" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export PYTHONPATH="$PWD/src" SFS_LLM_OFFLINE=1
.venv/bin/python -m sfs_rag.eval_retrieval
