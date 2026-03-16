#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

CONTAINER_NAME="media_bot_windows2"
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

STAMP="$(date +%Y%m%d_%H%M%S)"
SAFETY_DIR="$VERSIONS_DIR/rollback_pre_$STAMP"
mkdir -p "$SAFETY_DIR"

if [[ -d "$SCRIPT_DIR/app" ]]; then
  cp -a "$SCRIPT_DIR/app" "$SAFETY_DIR/"
fi
if [[ -d "$SCRIPT_DIR/config" ]]; then
  cp -a "$SCRIPT_DIR/config" "$SAFETY_DIR/"
fi
if [[ -d "$SCRIPT_DIR/data" ]]; then
  cp -a "$SCRIPT_DIR/data" "$SAFETY_DIR/"
fi
if [[ -f "$SCRIPT_DIR/Dockerfile" ]]; then
  cp -a "$SCRIPT_DIR/Dockerfile" "$SAFETY_DIR/"
fi
if [[ -f "$SCRIPT_DIR/docker-compose.yml" ]]; then
  cp -a "$SCRIPT_DIR/docker-compose.yml" "$SAFETY_DIR/"
fi
if [[ -f "$SCRIPT_DIR/.env" ]]; then
  cp -a "$SCRIPT_DIR/.env" "$SAFETY_DIR/"
fi
if [[ -f "$SCRIPT_DIR/.env.example" ]]; then
  cp -a "$SCRIPT_DIR/.env.example" "$SAFETY_DIR/"
fi

if [[ -d "$TARGET/app" ]]; then
  rm -rf "$SCRIPT_DIR/app"
  cp -a "$TARGET/app" "$SCRIPT_DIR/"
else
  echo "В версии нет папки app" >&2
  exit 1
fi

if [[ -d "$TARGET/config" ]]; then
  rm -rf "$SCRIPT_DIR/config"
  cp -a "$TARGET/config" "$SCRIPT_DIR/"
elif [[ -d "$TARGET/container_config" ]]; then
  rm -rf "$SCRIPT_DIR/config"
  cp -a "$TARGET/container_config" "$SCRIPT_DIR/config"
fi

if [[ -d "$TARGET/data" ]]; then
  rm -rf "$SCRIPT_DIR/data"
  cp -a "$TARGET/data" "$SCRIPT_DIR/"
elif [[ -d "$TARGET/container_data" ]]; then
  rm -rf "$SCRIPT_DIR/data"
  cp -a "$TARGET/container_data" "$SCRIPT_DIR/data"
fi

if [[ -f "$TARGET/Dockerfile" ]]; then
  cp -a "$TARGET/Dockerfile" "$SCRIPT_DIR/Dockerfile"
fi
if [[ -f "$TARGET/docker-compose.yml" ]]; then
  cp -a "$TARGET/docker-compose.yml" "$SCRIPT_DIR/docker-compose.yml"
fi
if [[ -f "$TARGET/.env" ]]; then
  cp -a "$TARGET/.env" "$SCRIPT_DIR/.env"
fi
if [[ -f "$TARGET/.env.example" ]]; then
  cp -a "$TARGET/.env.example" "$SCRIPT_DIR/.env.example"
fi

if [[ ! -f "$SCRIPT_DIR/data/bot.db" ]]; then
  echo "ERROR: После rollback не найден файл базы данных $SCRIPT_DIR/data/bot.db" >&2
  exit 1
fi

if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  DC=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  DC=(docker-compose)
else
  echo "docker compose not found" >&2
  exit 1
fi

"${DC[@]}" up -d --force-recreate --build

STATUS="$(docker inspect --format '{{.State.Status}}' "$CONTAINER_NAME" 2>/dev/null || true)"
if [[ "$STATUS" != "running" ]]; then
  echo "ERROR: Контейнер $CONTAINER_NAME не в статусе running после rollback" >&2
  exit 1
fi

docker exec "$CONTAINER_NAME" python -c "from pathlib import Path; import sqlite3; assert Path('/data/bot.db').exists(); assert Path('/app/config').exists(); sqlite3.connect('/data/bot.db').execute('select 1'); print('health-ok')" >/dev/null 2>&1

"${DC[@]}" ps
