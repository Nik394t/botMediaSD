#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VERSIONS_DIR="$SCRIPT_DIR/versions"
BACKUP_DIR="$VERSIONS_DIR/$(date +%Y%m%d_%H%M%S)"
mkdir -p "$BACKUP_DIR"
if [[ -d "$SCRIPT_DIR/app" ]]; then
  cp -a "$SCRIPT_DIR/app" "$BACKUP_DIR/"
fi
if [[ -d "$SCRIPT_DIR/config" ]]; then
  cp -a "$SCRIPT_DIR/config" "$BACKUP_DIR/"
fi
if [[ -d "$SCRIPT_DIR/data" ]]; then
  cp -a "$SCRIPT_DIR/data" "$BACKUP_DIR/"
fi
if [[ -f "$SCRIPT_DIR/Dockerfile" ]]; then
  cp -a "$SCRIPT_DIR/Dockerfile" "$BACKUP_DIR/"
fi
if [[ -f "$SCRIPT_DIR/docker-compose.yml" ]]; then
  cp -a "$SCRIPT_DIR/docker-compose.yml" "$BACKUP_DIR/"
fi
if [[ -f "$SCRIPT_DIR/.env.example" ]]; then
  cp -a "$SCRIPT_DIR/.env.example" "$BACKUP_DIR/"
fi

# Try to capture live container data/config (safety net for updates)
if command -v docker >/dev/null 2>&1 && docker ps -a --format '{{.Names}}' | grep -q '^media_bot$'; then
  docker cp media_bot:/app/config "$BACKUP_DIR/container_config" >/dev/null 2>&1 || true
  docker cp media_bot:/data "$BACKUP_DIR/container_data" >/dev/null 2>&1 || true
fi

if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  DC=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  DC=(docker-compose)
else
  echo "docker compose not found" >&2
  exit 1
fi

"${DC[@]}" build --no-cache
"${DC[@]}" up -d --force-recreate --build
"${DC[@]}" ps
