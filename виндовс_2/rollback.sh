#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VERSIONS_DIR="$SCRIPT_DIR/versions"
if [[ ! -d "$VERSIONS_DIR" ]]; then
  echo "versions directory not found: $VERSIONS_DIR" >&2
  exit 1
fi

VERSION="${1:-}"
if [[ -z "$VERSION" ]]; then
  echo "Доступные версии:"
  ls -1 "$VERSIONS_DIR" | sort
  echo ""
  read -r -p "Введите версию из списка: " VERSION
fi

TARGET="$VERSIONS_DIR/$VERSION"
if [[ ! -d "$TARGET" ]]; then
  echo "Версия не найдена: $VERSION" >&2
  exit 1
fi

if [[ -d "$TARGET/app" ]]; then
  rm -rf "$SCRIPT_DIR/app"
  cp -a "$TARGET/app" "$SCRIPT_DIR/"
else
  echo "В версии нет папки app" >&2
  exit 1
fi

if [[ -f "$TARGET/Dockerfile" ]]; then
  cp -a "$TARGET/Dockerfile" "$SCRIPT_DIR/Dockerfile"
fi
if [[ -f "$TARGET/docker-compose.yml" ]]; then
  cp -a "$TARGET/docker-compose.yml" "$SCRIPT_DIR/docker-compose.yml"
fi
if [[ -f "$TARGET/.env.example" ]]; then
  cp -a "$TARGET/.env.example" "$SCRIPT_DIR/.env.example"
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
