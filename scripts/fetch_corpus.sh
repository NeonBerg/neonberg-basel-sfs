#!/usr/bin/env bash
# Extract the team's extracted corpora from their git branches into data/ (git-ignored).
#   data/sfs-corpus/              <- Sid's corpus   (branch feat/sfs-corpus-pipeline)  = index base
#   data/kushal/verified-corpus/  <- Kushal's chunks (branch feature/data-retrieval)    = OCR supplement
#
#   bash scripts/fetch_corpus.sh            # pinned commits used for the documented results
#   LATEST=1 bash scripts/fetch_corpus.sh   # newest commit of each branch
set -euo pipefail
cd "$(dirname "$0")/.."
SID_REF="${SID_REF:-faa0048}"
KUSHAL_REF="${KUSHAL_REF:-3e5ad5a}"
git fetch -q origin feat/sfs-corpus-pipeline feature/data-retrieval
if [ "${LATEST:-0}" = "1" ]; then
  SID_REF=origin/feat/sfs-corpus-pipeline
  KUSHAL_REF=origin/feature/data-retrieval
fi
rm -rf data/sfs-corpus data/kushal
mkdir -p data/kushal
git archive "$SID_REF" sfs-corpus | tar -x -C data
parts=$(git ls-tree --name-only "$KUSHAL_REF" verified-corpus/ | grep 'chunks.part-')
git archive "$KUSHAL_REF" $parts | tar -x -C data/kushal
echo "Sid corpus:    $(git rev-parse --short "$SID_REF")    -> data/sfs-corpus ($(wc -l < data/sfs-corpus/chunks.jsonl) chunks)"
echo "Kushal chunks: $(git rev-parse --short "$KUSHAL_REF") -> data/kushal/verified-corpus ($(cat data/kushal/verified-corpus/chunks.part-*.jsonl | wc -l) chunks)"
