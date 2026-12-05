#!/bin/bash
#SBATCH --job-name=sfs-tables
#SBATCH --partition=boost_usr_prod
#SBATCH --qos=boost_qos_dbg
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --gres=gpu:1
#SBATCH --mem=64G
#SBATCH --time=00:30:00
#SBATCH --output=jobs/logs/%x-%j.out
# Rebuild PDF tables with Docling into artifacts/tables.jsonl (resumable: resubmit if the time runs out).
# Needs .venv-docling and the Docling models (see src/sfs_rag/tables.py).
#   sbatch -A <YOUR_PROJECT_ACCOUNT> jobs/tables_cineca.sbatch [--only SUBSTRING]
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$(pwd)}"
unset PYTHONPATH
export HF_HOME="$PWD/.hf_cache" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export PYTHONPATH="$PWD/src"
.venv-docling/bin/python -m sfs_rag.tables "$@"
