#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

CONTAINER_NAME="media_bot_windows2"
STAMP="$(date +%Y%m%d_%H%M%S)"
VERSIONS_DIR="$SCRIPT_DIR/versions"
BACKUP_DIR="$VERSIONS_DIR/$STAMP"
mkdir -p "$BACKUP_DIR" "$SCRIPT_DIR/data" "$SCRIPT_DIR/config"

if command -v docker >/dev/null 2>&1 && docker ps -a --format '{{.Names}}' | grep -q "^${CONTAINER_NAME}$"; then
  docker cp "${CONTAINER_NAME}:/data" "$BACKUP_DIR/container_data" >/dev/null 2>&1 || true
  docker cp "${CONTAINER_NAME}:/app/config" "$BACKUP_DIR/container_config" >/dev/null 2>&1 || true
  docker cp "${CONTAINER_NAME}:/data/." "$SCRIPT_DIR/data" >/dev/null 2>&1 || true
  if [[ ! -f "$SCRIPT_DIR/data/bot.db" ]]; then
    docker cp "${CONTAINER_NAME}:/app/data/." "$SCRIPT_DIR/data" >/dev/null 2>&1 || true
  fi
  docker cp "${CONTAINER_NAME}:/app/config/." "$SCRIPT_DIR/config" >/dev/null 2>&1 || true
fi

if [[ ! -f "$SCRIPT_DIR/data/bot.db" ]]; then
  echo "ERROR: Не найден файл базы данных $SCRIPT_DIR/data/bot.db" >&2
  exit 1
fi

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
if [[ -f "$SCRIPT_DIR/.env" ]]; then
  cp -a "$SCRIPT_DIR/.env" "$BACKUP_DIR/"
fi
if [[ -f "$SCRIPT_DIR/.env.example" ]]; then
  cp -a "$SCRIPT_DIR/.env.example" "$BACKUP_DIR/"
fi

cat > "$BACKUP_DIR/manifest.json" <<EOF
{
  "createdAt": "$STAMP",
  "containerName": "$CONTAINER_NAME",
  "dbFile": "data/bot.db",
  "configDir": "config",
  "envFile": ".env"
}
EOF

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
  echo "ERROR: Контейнер $CONTAINER_NAME не в статусе running" >&2
  exit 1
fi

docker exec "$CONTAINER_NAME" python -c "from pathlib import Path; import sqlite3; assert Path('/data/bot.db').exists(); assert Path('/app/config').exists(); sqlite3.connect('/data/bot.db').execute('select 1'); print('health-ok')" >/dev/null 2>&1

echo "health-ok" > "$BACKUP_DIR/health.txt"
"${DC[@]}" ps
