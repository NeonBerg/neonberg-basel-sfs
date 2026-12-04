# Windows PowerShell port of scripts/setup_env.sh (feature/pipeline) for a local RTX 50xx laptop. The pipeline repo is
# not modified. Differences from the Linux script:
#   - conda env (Python 3.12, required by the numpy 2.5 pin) instead of a venv inside the repo
#   - torch from the cu128 index (Blackwell sm_120 needs CUDA >= 12.8 wheels; cu126 has no sm_120 kernels)
#   - models go to a cache OUTSIDE the repo; only the 0.6B embedder is downloaded by default.
#     Qwen3-Embedding-8B (~16 GB bf16) needs >= 24 GB VRAM and is NOT downloaded unless -Download8B is given.
#   - no .env is created: no API key is needed for local retrieval tests (no LLM calls)
#
#   .\setup_env.ps1 [-EnvName sfs-pipeline] [-Repo <worktree>] [-HfHome <cache dir>] [-Download8B]
param(
    [string]$EnvName = "sfs-pipeline",
    [Parameter(Mandatory = $true)][string]$Repo,       # worktree of feature/pipeline
    [Parameter(Mandatory = $true)][string]$HfHome,     # model cache outside the repo
    [string]$TorchIndex = "https://download.pytorch.org/whl/cu128",
    [switch]$Download8B
)
$ErrorActionPreference = "Stop"
$conda = "$env:USERPROFILE\miniconda3\Scripts\conda.exe"
$py = "$env:USERPROFILE\miniconda3\envs\$EnvName\python.exe"
if (-not (Test-Path $py)) { & $conda create -y -q -n $EnvName python=3.12 }
& $py -m pip install -q --upgrade pip
& $py -m pip install -q torch --index-url $TorchIndex
& $py -m pip install -q -r (Join-Path $Repo "requirements-pipeline.txt")
& $py -c "import torch; assert torch.cuda.is_available(); print('torch', torch.__version__, 'CUDA', torch.version.cuda, torch.cuda.get_device_name(0), 'sm', torch.cuda.get_device_capability(0))"
New-Item -ItemType Directory -Force $HfHome | Out-Null
$env:HF_HOME = $HfHome; $env:HF_HUB_DISABLE_XET = "1"
$models = @("Qwen/Qwen3-Embedding-0.6B")
if ($Download8B) { Write-Warning "Qwen3-Embedding-8B: ~16 GB download, needs >= 24 GB VRAM in bf16"; $models += "Qwen/Qwen3-Embedding-8B" }
foreach ($m in $models) { & $py (Join-Path $PSScriptRoot "fetch_model.py") $m }   # stall watchdog + resume
"setup done. Per run:  `$env:PYTHONPATH='$Repo\src'; `$env:HF_HOME='$HfHome'; `$env:HF_HUB_OFFLINE='1';"
"  `$env:SFS_EMBED_MODEL='Qwen/Qwen3-Embedding-0.6B'; `$env:SFS_ARTIFACTS='<separate dir per model and corpus>'"
