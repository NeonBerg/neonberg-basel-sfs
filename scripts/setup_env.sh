#!/usr/bin/env bash
# Create the Python environment and pre-download the models.
# Run on a LOGIN node (compute nodes on Cineca/Alex usually have no internet).
#
#   VENV_DIR=$WORK/sfs/venv HF_HOME=$WORK/sfs/hf_cache TORCH_INDEX=https://download.pytorch.org/whl/cu126 \
#     bash scripts/setup_env.sh
#
# VENV_DIR / HF_HOME default to .venv and .hf_cache inside the repo. On clusters with a small $HOME quota,
# point them at $WORK/$FAST and they are symlinked into the repo, so all commands stay the same.
# TORCH_INDEX: pick the CUDA build your driver supports (nvidia-smi -> "CUDA Version"):
#   driver >= 570 -> cu128 ; >= 560 -> cu126 ; older -> check https://pytorch.org/get-started/locally/
set -euo pipefail
cd "$(dirname "$0")/.."
# Cineca: `module load python` puts its own pip on PYTHONPATH, which breaks the venv's pip.
unset PYTHONPATH
VENV_DIR="${VENV_DIR:-.venv}"
HF_HOME_DIR="${HF_HOME:-.hf_cache}"
TORCH_INDEX="${TORCH_INDEX:-https://download.pytorch.org/whl/cu126}"
PYTHON="${PYTHON:-python3}"

"$PYTHON" -c 'import sys; assert sys.version_info >= (3, 10), "need Python >= 3.10"'
"$PYTHON" -m venv "$VENV_DIR"
[ "$VENV_DIR" != ".venv" ] && ln -sfn "$VENV_DIR" .venv
mkdir -p "$HF_HOME_DIR"
[ "$HF_HOME_DIR" != ".hf_cache" ] && ln -sfn "$HF_HOME_DIR" .hf_cache

.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q torch --index-url "$TORCH_INDEX"
.venv/bin/pip install -q -r requirements-pipeline.txt

export HF_HOME="$PWD/.hf_cache" HF_HUB_DISABLE_XET=1   # Xet downloads hang on Cineca login nodes
.venv/bin/python - <<'EOF'
from huggingface_hub import snapshot_download
for m in ["Qwen/Qwen3-Embedding-8B", "Qwen/Qwen3-Reranker-0.6B"]:  # embedder ~16 GB
    print("downloaded", snapshot_download(m))
EOF
.venv/bin/python -c "import torch; print('torch', torch.__version__, 'CUDA build', torch.version.cuda)"
[ -f .env ] || { cp .env.example .env; echo "created .env from .env.example: fill in APERTUS_API_KEY"; }
echo "setup done"
