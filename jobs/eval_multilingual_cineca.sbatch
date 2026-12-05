#!/bin/bash
#SBATCH --job-name=sfs-evalml
#SBATCH --partition=boost_usr_prod
#SBATCH --qos=boost_qos_dbg
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --gres=gpu:1
#SBATCH --mem=64G
#SBATCH --time=00:30:00
#SBATCH --output=jobs/logs/%x-%j.out
# Cross-language retrieval check on Sid's generated + translated questions (see eval_multilingual.py).
# Needs artifacts/ and the LLM cache: run `python -m sfs_rag.eval_multilingual --rewrites` on a login node first (compute nodes have no internet).
#   sbatch -A <YOUR_PROJECT_ACCOUNT> jobs/eval_multilingual_cineca.sbatch
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$(pwd)}"
export HF_HOME="$PWD/.hf_cache" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export PYTHONPATH="$PWD/src" SFS_LLM_OFFLINE=1
.venv/bin/python -m sfs_rag.eval_multilingual
