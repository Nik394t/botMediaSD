#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$ROOT_DIR/windows_2"
TS="$(date +%Y%m%d_%H%M%S)"
OUT="/tmp/windows_2_sync_${TS}.zip"

if [[ ! -d "$SRC" ]]; then
  echo "windows_2 folder not found: $SRC" >&2
  exit 1
fi

zip -r "$OUT" "windows_2" >/dev/null

echo "$OUT"
