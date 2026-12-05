# Windows PowerShell port of scripts/fetch_corpus.sh (feature/pipeline). Does not modify the pipeline repo's tracked files.
#   .\fetch_corpus.ps1 -Repo <pipeline worktree>                         # pinned: Sid faa0048, Kushal 3e5ad5a -> <Repo>\data
#   .\fetch_corpus.ps1 -Repo <worktree> -Latest -Dest data-latest          # newest branch heads, separate folder
param(
    [Parameter(Mandatory = $true)][string]$Repo,
    [string]$SidRef = "faa0048",
    [string]$KushalRef = "3e5ad5a",
    [string]$Dest = "data",
    [switch]$Latest
)
$ErrorActionPreference = "Stop"
Set-Location $Repo
git fetch -q origin feat/sfs-corpus-pipeline feature/data-retrieval
if ($Latest) { $SidRef = "origin/feat/sfs-corpus-pipeline"; $KushalRef = "origin/feature/data-retrieval" }
$out = Join-Path $Repo $Dest
foreach ($d in @("sfs-corpus", "kushal")) { $p = Join-Path $out $d; if (Test-Path $p) { Remove-Item -Recurse -Force $p } }
New-Item -ItemType Directory -Force (Join-Path $out "kushal") | Out-Null
$tmp = Join-Path $env:TEMP ("sfs_fetch_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $tmp | Out-Null
try {
    git archive --format=tar -o "$tmp\sid.tar" $SidRef sfs-corpus
    tar -xf "$tmp\sid.tar" -C $out
    $parts = @(git ls-tree --name-only $KushalRef verified-corpus/ | Where-Object { $_ -match "chunks\.part-" })
    git archive --format=tar -o "$tmp\kushal.tar" $KushalRef @parts
    tar -xf "$tmp\kushal.tar" -C (Join-Path $out "kushal")
} finally { Remove-Item -Recurse -Force $tmp }
$sid = (Get-Content (Join-Path $out "sfs-corpus\chunks.jsonl") -Encoding UTF8 | Measure-Object -Line).Lines
$kus = 0; Get-ChildItem (Join-Path $out "kushal\verified-corpus") -Filter "chunks.part-*.jsonl" | ForEach-Object { $kus += (Get-Content $_.FullName -Encoding UTF8 | Measure-Object -Line).Lines }
"Sid corpus:    $(git rev-parse --short $SidRef) -> $Dest\sfs-corpus ($sid chunks)"
"Kushal chunks: $(git rev-parse --short $KushalRef) -> $Dest\kushal\verified-corpus ($kus chunks)"
