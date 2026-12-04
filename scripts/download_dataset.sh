#!/usr/bin/env bash
# Download and unpack the SFS dataset zip (1.05 GB, 819 files) from WeTransfer, no browser needed.
# Run on a login node (needs internet). The link is valid until 10 Dec 2026.
#
#   bash scripts/download_dataset.sh [DEST_DIR] [WETRANSFER_URL]
#   default DEST_DIR = ../sfs_dataset, default URL = official challenge link
set -euo pipefail
DEST="${1:-../sfs_dataset}"
URL="${2:-https://we.tl/t-kNrVE1Boqb4Vxx0g}"
mkdir -p "$DEST"
# short link -> https://wetransfer.com/downloads/<transfer_id>/<security_hash>?...
LONG=$(curl -sIL -m 60 -o /dev/null -w '%{url_effective}' "$URL")
TID=$(echo "$LONG" | sed -E 's#.*/downloads/([0-9a-f]+)/([0-9a-f]+).*#\1#')
HASH=$(echo "$LONG" | sed -E 's#.*/downloads/([0-9a-f]+)/([0-9a-f]+).*#\2#')
DIRECT=$(curl -s -m 60 -X POST "https://wetransfer.com/api/v4/transfers/$TID/download" \
  -H 'Content-Type: application/json' -H 'x-requested-with: XMLHttpRequest' \
  -d "{\"security_hash\":\"$HASH\",\"intent\":\"entire_transfer\"}" \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["direct_link"])')
curl -sSL -o "$DEST/SFS_HackApertus_Basel_2026.zip" "$DIRECT"
unzip -tq "$DEST/SFS_HackApertus_Basel_2026.zip"
unzip -q -o "$DEST/SFS_HackApertus_Basel_2026.zip" -d "$DEST/extracted"
echo "files: $(find "$DEST/extracted" -type f | wc -l) (expected 819) -> $DEST/extracted/SFS_HackApertus_Basel_2026"
